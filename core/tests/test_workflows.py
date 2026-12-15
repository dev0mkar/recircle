"""
Complete donation, exchange and lending lifecycles, driven through HTTP
(the same URLs the browser uses), with database state checked after each step.
"""

from datetime import timedelta

from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import Item, SharingRequest
from core.services import sharing_service
from core.services.sharing_service import SharingError

from .helpers import RcTestCase, make_item, make_request, make_user

Status = SharingRequest.Status
ItemStatus = Item.Status


class WorkflowBase(RcTestCase):
    def setUp(self):
        super().setUp()
        self.owner = make_user("owner", name="Owner Person")
        self.asha = make_user("asha", name="Asha Rao")
        self.owner_client = self.login(self.owner, Client())
        self.asha_client = self.login(self.asha, Client())

    def act(self, client, action, req):
        return client.post(reverse(f"core:request_{action}", args=[req.pk]))

    def refresh(self, *objects):
        for obj in objects:
            obj.refresh_from_db()


class DonationWorkflowTests(WorkflowBase):
    def test_full_donation(self):
        book = make_item(self.owner, title="Chemistry book")
        self.asha_client.post(reverse("core:request_create", args=[book.pk]), {"message": "Please"})
        req = SharingRequest.objects.get()
        self.assertEqual((req.status, req.sharing_type), (Status.PENDING, "donate"))

        self.act(self.owner_client, "accept", req)
        self.refresh(req, book)
        self.assertEqual(req.status, Status.ACCEPTED)
        self.assertIsNotNone(req.accepted_at)
        self.assertEqual(book.status, ItemStatus.RESERVED)

        self.act(self.owner_client, "handover", req)
        self.refresh(req, book)
        self.assertEqual(req.status, Status.COMPLETED)
        self.assertIsNotNone(req.completed_at)
        self.assertEqual(book.status, ItemStatus.GIVEN)
        self.assertEqual(book.owner, self.owner)  # history: original listing keeps its owner

        # Given item is gone from Explore and cannot be requested again
        self.assertNotContains(self.client.get(reverse("core:explore")), "Chemistry book")
        ravi = make_user("ravi")
        with self.assertRaises(SharingError):
            sharing_service.create_request(requester=ravi, item_id=book.pk)

    def test_requester_cannot_confirm_handover(self):
        book = make_item(self.owner)
        req = make_request(book, self.asha)
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        self.assertEqual(self.act(self.asha_client, "handover", req).status_code, 403)
        self.refresh(book)
        self.assertEqual(book.status, ItemStatus.RESERVED)

    def test_cancel_accepted_before_handover_returns_item_to_available(self):
        book = make_item(self.owner)
        req = make_request(book, self.asha)
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        self.act(self.asha_client, "cancel", req)
        self.refresh(req, book)
        self.assertEqual(req.status, Status.CANCELLED)
        self.assertEqual(book.status, ItemStatus.AVAILABLE)

    def test_owner_can_also_cancel_accepted_before_handover(self):
        book = make_item(self.owner)
        req = make_request(book, self.asha)
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        self.act(self.owner_client, "cancel", req)
        self.refresh(req, book)
        self.assertEqual(req.status, Status.CANCELLED)
        self.assertEqual(book.status, ItemStatus.AVAILABLE)

    def test_cannot_cancel_after_handover(self):
        book = make_item(self.owner)
        req = make_request(book, self.asha)
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        sharing_service.confirm_handover(owner=self.owner, request_id=req.pk)
        with self.assertRaises(SharingError):
            sharing_service.cancel_request(user=self.asha, request_id=req.pk)

    def test_item_cannot_be_donated_twice(self):
        book = make_item(self.owner)
        ravi = make_user("ravi")
        first = make_request(book, self.asha)
        second = make_request(book, ravi)
        sharing_service.accept_request(owner=self.owner, request_id=first.pk)
        sharing_service.confirm_handover(owner=self.owner, request_id=first.pk)
        self.refresh(second)
        self.assertEqual(second.status, Status.REJECTED)
        with self.assertRaises(SharingError):
            sharing_service.accept_request(owner=self.owner, request_id=second.pk)


class ExchangeWorkflowTests(WorkflowBase):
    def test_full_two_item_exchange(self):
        target = make_item(self.owner, title="Owner's drafter", sharing_type="exchange")
        offered = make_item(self.asha, title="Asha's calculator", sharing_type="exchange")

        self.asha_client.post(reverse("core:request_create", args=[target.pk]), {"offered_item": offered.pk})
        req = SharingRequest.objects.get()
        self.assertEqual(req.offered_item, offered)

        self.act(self.owner_client, "accept", req)
        self.refresh(req, target, offered)
        self.assertEqual(req.status, Status.ACCEPTED)
        self.assertEqual((target.status, offered.status), (ItemStatus.RESERVED, ItemStatus.RESERVED))

        self.act(self.owner_client, "handover", req)
        self.refresh(req, target, offered)
        self.assertEqual(req.status, Status.COMPLETED)
        self.assertEqual((target.status, offered.status), (ItemStatus.GIVEN, ItemStatus.GIVEN))
        # Original ownership preserved for history
        self.assertEqual(target.owner, self.owner)
        self.assertEqual(offered.owner, self.asha)

    def test_cancel_accepted_exchange_releases_both_items(self):
        target = make_item(self.owner, sharing_type="exchange")
        offered = make_item(self.asha, title="Offered", sharing_type="exchange")
        req = SharingRequest.objects.create(item=target, requester=self.asha, sharing_type="exchange",
                                            offered_item=offered)
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        self.act(self.asha_client, "cancel", req)
        self.refresh(target, offered)
        self.assertEqual((target.status, offered.status), (ItemStatus.AVAILABLE, ItemStatus.AVAILABLE))

    def test_offered_item_cannot_be_edited_or_deleted_while_reserved(self):
        target = make_item(self.owner, sharing_type="exchange")
        offered = make_item(self.asha, title="Offered", sharing_type="exchange")
        req = SharingRequest.objects.create(item=target, requester=self.asha, sharing_type="exchange",
                                            offered_item=offered)
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        self.asha_client.post(reverse("core:item_delete", args=[offered.pk]))
        self.refresh(offered)
        self.assertFalse(offered.is_archived)
        self.assertEqual(offered.status, ItemStatus.RESERVED)


class LendingWorkflowTests(WorkflowBase):
    def setUp(self):
        super().setUp()
        self.calc = make_item(self.owner, title="Casio fx-991", sharing_type="lend")
        self.due = timezone.localdate() + timedelta(days=7)

    def borrow(self):
        self.asha_client.post(reverse("core:request_create", args=[self.calc.pk]),
                              {"return_date": self.due.isoformat()})
        return SharingRequest.objects.get(item=self.calc, status=Status.PENDING)

    def test_full_lend_and_return_and_lend_again(self):
        req = self.borrow()
        self.act(self.owner_client, "accept", req)
        self.refresh(req, self.calc)
        self.assertEqual(self.calc.status, ItemStatus.RESERVED)

        self.act(self.owner_client, "handover", req)
        self.refresh(req, self.calc)
        self.assertEqual(req.status, Status.ACCEPTED)
        self.assertIsNotNone(req.handed_over_at)
        self.assertTrue(req.is_active_loan)
        self.assertFalse(req.is_overdue)
        self.assertEqual(self.calc.status, ItemStatus.LENT)

        # Borrower sees due date; requester cannot mark returned
        page = self.asha_client.get(reverse("core:request_detail", args=[req.pk]))
        self.assertContains(page, "Due back on")
        self.assertEqual(self.act(self.asha_client, "return", req).status_code, 403)

        self.act(self.owner_client, "return", req)
        self.refresh(req, self.calc)
        self.assertEqual(req.status, Status.COMPLETED)
        self.assertIsNotNone(req.returned_at)
        self.assertEqual(self.calc.status, ItemStatus.AVAILABLE)

        # Item is lendable again; history is preserved
        ravi = make_user("ravi")
        sharing_service.create_request(requester=ravi, item_id=self.calc.pk, return_date=self.due)
        self.assertEqual(SharingRequest.objects.filter(item=self.calc).count(), 2)

    def test_no_simultaneous_loans(self):
        first = self.borrow()
        second = make_request(self.calc, make_user("ravi"), return_date=self.due)
        sharing_service.accept_request(owner=self.owner, request_id=first.pk)
        sharing_service.confirm_handover(owner=self.owner, request_id=first.pk)
        self.refresh(second)
        self.assertEqual(second.status, Status.REJECTED)
        with self.assertRaises(SharingError):
            sharing_service.create_request(requester=make_user("neha"), item_id=self.calc.pk,
                                           return_date=self.due)

    def test_overdue_indicator(self):
        req = self.borrow()
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        sharing_service.confirm_handover(owner=self.owner, request_id=req.pk)
        SharingRequest.objects.filter(pk=req.pk).update(return_date=timezone.localdate() - timedelta(days=2))
        req.refresh_from_db()
        self.assertTrue(req.is_overdue)
        self.assertIn(req, sharing_service.overdue_loans())
        page = self.owner_client.get(reverse("core:request_detail", args=[req.pk]))
        self.assertContains(page, "This loan is overdue")
        listing = self.owner_client.get(reverse("core:received_requests"))
        self.assertContains(listing, "Overdue")

    def test_due_today_is_not_overdue(self):
        req = self.borrow()
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        sharing_service.confirm_handover(owner=self.owner, request_id=req.pk)
        SharingRequest.objects.filter(pk=req.pk).update(return_date=timezone.localdate())
        req.refresh_from_db()
        self.assertFalse(req.is_overdue)

    def test_lent_item_cannot_be_returned_twice(self):
        req = self.borrow()
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        sharing_service.confirm_handover(owner=self.owner, request_id=req.pk)
        sharing_service.confirm_return(owner=self.owner, request_id=req.pk)
        with self.assertRaises(SharingError):
            sharing_service.confirm_return(owner=self.owner, request_id=req.pk)

    def test_available_actions_follow_state(self):
        req = self.borrow()
        self.assertEqual(sharing_service.available_actions(req, self.owner), {"accept", "reject"})
        self.assertEqual(sharing_service.available_actions(req, self.asha), {"cancel"})
        sharing_service.accept_request(owner=self.owner, request_id=req.pk)
        req.refresh_from_db()
        self.assertEqual(sharing_service.available_actions(req, self.owner), {"handover", "cancel"})
        sharing_service.confirm_handover(owner=self.owner, request_id=req.pk)
        req.refresh_from_db()
        self.assertEqual(sharing_service.available_actions(req, self.owner), {"return"})
        self.assertEqual(sharing_service.available_actions(req, self.asha), set())
