"""
Real concurrency tests: do threads, har ek apne MySQL connection ke saath,
ek hi waqt (Barrier) par conflicting actions karte hain.

TransactionTestCase use hota hai (TestCase nahi), kyunki TestCase har test ko
ek transaction mein lapet deta hai; tab threads ek dusre ka committed data
nahi dekh paate aur row locks ka asli behaviour test nahi hota.

SQLite par select_for_update() kuch nahi karta, isliye ye tests sirf MySQL
par chalte hain (baaki jagah "skipped" report hote hain).
"""

import threading
import unittest
from datetime import timedelta

from django.core.cache import cache
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from core.models import Item, SharingRequest
from core.services import sharing_service
from core.services.sharing_service import SharingError

from .helpers import make_item, make_request, make_user

Status = SharingRequest.Status


def run_concurrently(*callables):
    """Saare callables ko alag threads mein ek saath chalata hai. Results/errors list lautata hai."""
    barrier = threading.Barrier(len(callables))
    results = [None] * len(callables)

    def worker(index, func):
        try:
            barrier.wait(timeout=10)
            results[index] = ("ok", func())
        except Exception as error:  # noqa: BLE001 - test collects every outcome
            results[index] = ("error", error)
        finally:
            connections.close_all()  # har thread ka apna connection band

    threads = [threading.Thread(target=worker, args=(i, f)) for i, f in enumerate(callables)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return results


@unittest.skipUnless(connection.vendor == "mysql", "Row locking (SELECT ... FOR UPDATE) needs MySQL")
class ConcurrencyTests(TransactionTestCase):
    reset_sequences = False

    def setUp(self):
        cache.clear()
        self.owner = make_user("owner")
        self.asha = make_user("asha")
        self.ravi = make_user("ravi")

    def test_two_acceptances_for_same_item_only_one_wins(self):
        item = make_item(self.owner)
        first = make_request(item, self.asha)
        second = make_request(item, self.ravi)

        results = run_concurrently(
            lambda: sharing_service.accept_request(owner=self.owner, request_id=first.pk),
            lambda: sharing_service.accept_request(owner=self.owner, request_id=second.pk),
        )

        outcomes = sorted(kind for kind, _ in results)
        self.assertEqual(outcomes, ["error", "ok"], results)
        error = next(value for kind, value in results if kind == "error")
        self.assertIsInstance(error, SharingError)
        statuses = sorted(SharingRequest.objects.filter(item=item).values_list("status", flat=True))
        self.assertEqual(statuses, [Status.ACCEPTED, Status.REJECTED])
        item.refresh_from_db()
        self.assertEqual(item.status, Item.Status.RESERVED)

    def test_duplicate_request_race_creates_only_one(self):
        item = make_item(self.owner)
        results = run_concurrently(
            lambda: sharing_service.create_request(requester=self.asha, item_id=item.pk),
            lambda: sharing_service.create_request(requester=self.asha, item_id=item.pk),
        )
        self.assertEqual(sorted(kind for kind, _ in results), ["error", "ok"], results)
        self.assertEqual(SharingRequest.objects.filter(item=item, requester=self.asha).count(), 1)

    def test_crossing_exchanges_do_not_deadlock_and_only_one_wins(self):
        """
        A (owner ka) aur B (asha ka). Request 1: asha B dekar A maangti hai.
        Request 2: owner A dekar B maangta hai. Dono ek saath accept hon:
        consistent lock order (pk ascending) ki wajah se deadlock nahi hota
        aur sirf ek exchange accept hota hai.
        """
        item_a = make_item(self.owner, title="A", sharing_type="exchange")
        item_b = make_item(self.asha, title="B", sharing_type="exchange")
        asha_wants_a = SharingRequest.objects.create(item=item_a, requester=self.asha,
                                                     sharing_type="exchange", offered_item=item_b)
        owner_wants_b = SharingRequest.objects.create(item=item_b, requester=self.owner,
                                                      sharing_type="exchange", offered_item=item_a)

        results = run_concurrently(
            lambda: sharing_service.accept_request(owner=self.owner, request_id=asha_wants_a.pk),
            lambda: sharing_service.accept_request(owner=self.asha, request_id=owner_wants_b.pk),
        )

        self.assertEqual(sorted(kind for kind, _ in results), ["error", "ok"], results)
        accepted = SharingRequest.objects.filter(status=Status.ACCEPTED).count()
        self.assertEqual(accepted, 1)
        statuses = set(Item.objects.filter(pk__in=[item_a.pk, item_b.pk]).values_list("status", flat=True))
        self.assertEqual(statuses, {Item.Status.RESERVED})

    def test_accept_races_with_owner_deleting_item(self):
        from core.services import item_service
        item = make_item(self.owner)
        req = make_request(item, self.asha)
        results = run_concurrently(
            lambda: sharing_service.accept_request(owner=self.owner, request_id=req.pk),
            lambda: item_service.remove_item(item.pk, actor=self.owner),
        )
        item.refresh_from_db()
        req.refresh_from_db()
        # Exactly one consistent end state:
        # accepted + reserved (archive blocked), or archived + request rejected.
        if req.status == Status.ACCEPTED:
            self.assertEqual(item.status, Item.Status.RESERVED)
            self.assertFalse(item.is_archived)
        else:
            self.assertTrue(item.is_archived)
            self.assertEqual(req.status, Status.REJECTED)
        self.assertIn("ok", [kind for kind, _ in results])

    def test_two_borrowers_cannot_get_same_item(self):
        item = make_item(self.owner, sharing_type="lend")
        due = timezone.localdate() + timedelta(days=5)
        first = make_request(item, self.asha, return_date=due)
        second = make_request(item, self.ravi, return_date=due)
        run_concurrently(
            lambda: sharing_service.accept_request(owner=self.owner, request_id=first.pk),
            lambda: sharing_service.accept_request(owner=self.owner, request_id=second.pk),
        )
        self.assertEqual(SharingRequest.objects.filter(item=item, status=Status.ACCEPTED).count(), 1)
