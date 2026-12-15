"""
Sharing request lifecycle: create, accept, reject, cancel, handover, return.

Har state change ke rules yahan hain, views mein nahi. Har function:
  1. transaction.atomic() kholta hai (sab ya kuch nahi),
  2. involved item rows ko select_for_update() se lock karta hai
     (hamesha item_id ke ascending order mein, taaki do transactions ek
     dusre ka wait karte hue deadlock na karein),
  3. lock ke BAAD fresh data par saari checks dobara karta hai,
  4. phir status badalta hai.
Isse do owners/requesters ek saath click karein tab bhi ek item do logon ko
allocate nahi ho sakta.

State machine (request):
    pending  --accept-->  accepted  --handover(donate/exchange)-->  completed
    pending  --reject-->  rejected
    pending  --cancel (requester)-->  cancelled
    accepted --cancel before handover (either participant)-->  cancelled
    accepted --handover(lend)--> accepted + handed_over_at --return--> completed

State machine (item):
    available --accept--> reserved --handover--> given (donate/exchange)
                                     --handover--> lent --return--> available (lend)
    reserved --cancel--> available
"""

from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from core.models import Item, SharingRequest
from core.services.item_service import close_pending_requests

MAX_LOAN_DAYS = 90

Status = SharingRequest.Status
ItemStatus = Item.Status


class SharingError(Exception):
    """Business rule violation. Message user ko dikhane layak hai."""


# ---------------------------------------------------------------------------
# Locking helpers
# ---------------------------------------------------------------------------

def _lock_items(item_ids):
    """Items ko pk order mein lock karta hai. {item_id: Item} lautata hai."""
    ids = sorted({item_id for item_id in item_ids if item_id is not None})
    locked = Item.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    return {item.pk: item for item in locked}


def _lock_request(request_id):
    """
    Request aur uske items lock karta hai. Lock order hamesha:
    pehle items (pk order), phir request row. Sab functions yahi order
    follow karte hain.
    """
    ids = SharingRequest.objects.filter(pk=request_id).values("item_id", "offered_item_id").first()
    if ids is None:
        raise SharingRequest.DoesNotExist
    items = _lock_items([ids["item_id"], ids["offered_item_id"]])
    sharing_request = (
        # of=("self",): sirf request row lock ho, JOIN wali users row nahi.
        SharingRequest.objects.select_for_update(of=("self",))
        .select_related("requester")
        .get(pk=request_id)
    )
    sharing_request.item = items[sharing_request.item_id]
    if sharing_request.offered_item_id:
        sharing_request.offered_item = items[sharing_request.offered_item_id]
    return sharing_request, items


def _require_owner(sharing_request, user):
    if sharing_request.item.owner_id != user.pk:
        raise PermissionDenied


def _involved_items(sharing_request):
    items = [sharing_request.item]
    if sharing_request.offered_item_id:
        items.append(sharing_request.offered_item)
    return items


def _set_items_status(items, status):
    for item in items:
        item.status = status
        item.save(update_fields=["status", "updated_at"])


# ---------------------------------------------------------------------------
# Validation helpers (also used by forms)
# ---------------------------------------------------------------------------

def validate_return_date(return_date, today=None):
    today = today or timezone.localdate()
    if return_date is None:
        raise SharingError("Please choose a return date.")
    if return_date <= today:
        raise SharingError("The return date must be after today.")
    if return_date > today + timedelta(days=MAX_LOAN_DAYS):
        raise SharingError(f"Loans can be at most {MAX_LOAN_DAYS} days long.")


def has_active_request(user, item):
    return SharingRequest.objects.filter(
        item=item, requester=user, status__in=SharingRequest.ACTIVE_STATUSES,
    ).exists()


def exchange_offer_choices(user, target_item=None):
    """Requester ke apne available exchange items, jo wo offer kar sakta hai."""
    items = Item.objects.filter(
        owner=user, sharing_type=Item.SharingType.EXCHANGE,
        status=ItemStatus.AVAILABLE, is_archived=False,
    )
    if target_item is not None:
        items = items.exclude(pk=target_item.pk)
    return items.order_by("title")


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------

def create_request(*, requester, item_id, message="", return_date=None, offered_item_id=None):
    """
    Nayi request. Type hamesha item ka sharing_type hota hai (client choose
    nahi karta). Requester hamesha logged-in user hota hai.
    """
    with transaction.atomic():
        items = _lock_items([item_id, offered_item_id])
        item = items.get(item_id)
        if item is None or item.is_archived or not item.owner.is_active:
            raise SharingError("This item is no longer listed.")
        if item.owner_id == requester.pk:
            raise SharingError("You cannot request your own item.")
        if requester.is_admin:
            raise SharingError("Administrator accounts cannot request items.")
        if item.status != ItemStatus.AVAILABLE:
            raise SharingError("This item is not available right now.")
        # Item row lock hai, isliye ye check aur create ke beech koi aur
        # transaction isi item par request nahi bana sakta (duplicate race nahi).
        if has_active_request(requester, item):
            raise SharingError("You already have an active request for this item.")

        offered_item = None
        if item.sharing_type == Item.SharingType.EXCHANGE:
            offered_item = items.get(offered_item_id)
            if offered_item is None:
                raise SharingError("Choose one of your exchange items to offer.")
            if offered_item.owner_id != requester.pk:
                raise PermissionDenied
            if (offered_item.sharing_type != Item.SharingType.EXCHANGE
                    or offered_item.is_archived
                    or offered_item.status != ItemStatus.AVAILABLE):
                raise SharingError("The item you offered is not available for exchange.")
            return_date = None
        elif item.sharing_type == Item.SharingType.LEND:
            validate_return_date(return_date)
        else:
            return_date = None

        return SharingRequest.objects.create(
            item=item,
            requester=requester,
            sharing_type=item.sharing_type,
            offered_item=offered_item,
            message=(message or "").strip()[:1000],
            return_date=return_date,
        )


# ---------------------------------------------------------------------------
# Owner decisions
# ---------------------------------------------------------------------------

def accept_request(*, owner, request_id):
    """
    Owner request accept karta hai. Lock ke baad dobara check:
    request abhi bhi pending hai, saare items available hain. Phir items
    reserved, aur in items se judi baaki pending requests band.
    """
    with transaction.atomic():
        sharing_request, _ = _lock_request(request_id)
        _require_owner(sharing_request, owner)
        if sharing_request.status != Status.PENDING:
            raise SharingError("Only pending requests can be accepted.")
        if not sharing_request.requester.is_active:
            raise SharingError("The requester's account is no longer active.")

        involved = _involved_items(sharing_request)
        for item in involved:
            if item.is_archived or item.status != ItemStatus.AVAILABLE:
                raise SharingError(f'"{item.title}" is no longer available, so this request cannot be accepted.')
        if sharing_request.offered_item_id and sharing_request.offered_item.owner_id != sharing_request.requester_id:
            raise SharingError("The offered item no longer belongs to the requester.")

        sharing_request.status = Status.ACCEPTED
        sharing_request.accepted_at = timezone.now()
        sharing_request.save(update_fields=["status", "accepted_at", "updated_at"])
        _set_items_status(involved, ItemStatus.RESERVED)
        close_pending_requests([item.pk for item in involved], exclude_request_id=sharing_request.pk)
        return sharing_request


def reject_request(*, owner, request_id):
    with transaction.atomic():
        sharing_request, _ = _lock_request(request_id)
        _require_owner(sharing_request, owner)
        if sharing_request.status != Status.PENDING:
            raise SharingError("Only pending requests can be rejected.")
        sharing_request.status = Status.REJECTED
        sharing_request.save(update_fields=["status", "updated_at"])
        return sharing_request


def cancel_request(*, user, request_id):
    """
    - Pending: sirf requester cancel kar sakta hai.
    - Accepted (handover se pehle): requester ya owner, dono. Items wapas available.
    - Handover ke baad cancel nahi hota.
    """
    with transaction.atomic():
        sharing_request, _ = _lock_request(request_id)
        is_requester = sharing_request.requester_id == user.pk
        is_owner = sharing_request.item.owner_id == user.pk
        if not (is_requester or is_owner):
            raise PermissionDenied

        if sharing_request.status == Status.PENDING:
            if not is_requester:
                raise SharingError("As the owner you can reject this request instead.")
        elif sharing_request.status == Status.ACCEPTED:
            if sharing_request.handed_over_at is not None:
                raise SharingError("The item has already been handed over, so this cannot be cancelled.")
            _set_items_status(_involved_items(sharing_request), ItemStatus.AVAILABLE)
        else:
            raise SharingError("This request is already closed.")

        sharing_request.status = Status.CANCELLED
        sharing_request.save(update_fields=["status", "updated_at"])
        return sharing_request


# ---------------------------------------------------------------------------
# Handover and return
# ---------------------------------------------------------------------------

def confirm_handover(*, owner, request_id):
    """
    Owner confirm karta hai ki item de diya.
      donate   -> item given, request completed
      exchange -> dono items given, request completed
      lend     -> item lent, request accepted hi rehti hai (loan chal raha hai)
    """
    with transaction.atomic():
        sharing_request, _ = _lock_request(request_id)
        _require_owner(sharing_request, owner)
        if sharing_request.status != Status.ACCEPTED or sharing_request.handed_over_at is not None:
            raise SharingError("Only accepted requests that are waiting for handover can be confirmed.")
        involved = _involved_items(sharing_request)
        if any(item.status != ItemStatus.RESERVED for item in involved):
            raise SharingError("The items are not reserved for this request.")

        now = timezone.now()
        sharing_request.handed_over_at = now
        if sharing_request.sharing_type == Item.SharingType.LEND:
            _set_items_status(involved, ItemStatus.LENT)
            sharing_request.save(update_fields=["handed_over_at", "updated_at"])
        else:
            _set_items_status(involved, ItemStatus.GIVEN)
            sharing_request.status = Status.COMPLETED
            sharing_request.completed_at = now
            sharing_request.save(update_fields=["status", "handed_over_at", "completed_at", "updated_at"])
        return sharing_request


def confirm_return(*, owner, request_id):
    """Lending: owner confirm karta hai ki item wapas mil gaya. Item phir available."""
    with transaction.atomic():
        sharing_request, _ = _lock_request(request_id)
        _require_owner(sharing_request, owner)
        if not sharing_request.is_active_loan:
            raise SharingError("Only items that are currently lent out can be marked as returned.")
        if sharing_request.item.status != ItemStatus.LENT:
            raise SharingError("This item is not marked as lent.")

        now = timezone.now()
        _set_items_status([sharing_request.item], ItemStatus.AVAILABLE)
        sharing_request.status = Status.COMPLETED
        sharing_request.returned_at = now
        sharing_request.completed_at = now
        sharing_request.save(update_fields=["status", "returned_at", "completed_at", "updated_at"])
        return sharing_request


# ---------------------------------------------------------------------------
# Read helpers
# ---------------------------------------------------------------------------

def available_actions(sharing_request, user):
    """
    Is user ke liye is request par kaun se buttons dikhane hain. Sirf UI ke
    liye hai; har action ka function apni checks khud dobara karta hai.
    """
    if user is None:
        return set()
    is_owner = sharing_request.item.owner_id == user.pk
    is_requester = sharing_request.requester_id == user.pk
    actions = set()
    if sharing_request.status == Status.PENDING:
        if is_owner:
            actions |= {"accept", "reject"}
        if is_requester:
            actions.add("cancel")
    elif sharing_request.status == Status.ACCEPTED:
        if sharing_request.handed_over_at is None:
            if is_owner:
                actions.add("handover")
            if is_owner or is_requester:
                actions.add("cancel")
        elif sharing_request.is_active_loan and is_owner:
            actions.add("return")
    return actions


def requests_for_participant(user):
    """Requests jinmein user requester ya item owner hai (detail page access)."""
    from django.db.models import Q
    return SharingRequest.objects.filter(Q(requester=user) | Q(item__owner=user))


def active_loans():
    return SharingRequest.objects.filter(
        sharing_type=Item.SharingType.LEND, status=Status.ACCEPTED, handed_over_at__isnull=False,
    )


def overdue_loans(today=None):
    return active_loans().filter(return_date__lt=today or timezone.localdate())
