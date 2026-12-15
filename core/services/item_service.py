"""
Item listing business logic: create, edit rules, delete vs archive.

Views sirf HTTP sambhalte hain; "kya allowed hai" ke rules yahan hain, taaki
student pages aur admin panel dono same rules use karein.
"""

from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q

from core.models import Item, SharingRequest


class ItemError(Exception):
    """Business rule violation; message user ko dikhaya ja sakta hai."""


def visible_items():
    """Public listings: archived nahi, aur owner ka account active hai."""
    return Item.objects.filter(is_archived=False, owner__is_active=True)


def search_available_items(*, query=None, category=None, sharing_type=None, condition=None, sort="newest"):
    """
    Explore page ka QuerySet. Sirf available items. Q objects se title YA
    description mein keyword dhoondhte hain. ORM parameters escape karta hai,
    isliye user ka text SQL injection nahi kar sakta.
    select_related: owner aur category ek hi JOIN query mein aa jaate hain
    (warna har card ke liye alag query = N+1 problem).
    """
    items = visible_items().filter(status=Item.Status.AVAILABLE).select_related("owner", "category")
    if query:
        for word in query.split()[:5]:
            items = items.filter(Q(title__icontains=word) | Q(description__icontains=word))
    if category:
        items = items.filter(category=category)
    if sharing_type:
        items = items.filter(sharing_type=sharing_type)
    if condition:
        items = items.filter(condition=condition)
    ordering = "created_at" if sort == "oldest" else "-created_at"
    return items.order_by(ordering, "-item_id" if ordering.startswith("-") else "item_id")


def create_item(form, owner):
    """
    Owner hamesha logged-in user (request.current_user) hota hai aur status
    hamesha 'available'. Form in fields ko accept hi nahi karta.
    """
    item = form.save(commit=False)
    item.owner = owner
    item.status = Item.Status.AVAILABLE
    item.is_archived = False
    item.save()
    return item


def edit_block_reason(item):
    """Item edit nahi ho sakta to reason string, warna None."""
    if item.is_archived:
        return "This listing has been removed."
    if item.status != Item.Status.AVAILABLE:
        return (f"This item is {item.get_status_display().lower()} as part of a sharing "
                "agreement, so it can no longer be edited.")
    return None


def _has_pending_requests(item):
    return SharingRequest.objects.filter(
        Q(item=item) | Q(offered_item=item), status=SharingRequest.Status.PENDING,
    ).exists()


def _delete_file_after_commit(name):
    if name:
        transaction.on_commit(lambda: default_storage.delete(name))


def save_item_changes(form, owner):
    """
    Edit form save karta hai. Item row lock hoti hai taaki isi waqt koi
    request accept ho rahi ho to dono aapas mein na takrayein.
    """
    with transaction.atomic():
        current = Item.objects.select_for_update().get(pk=form.instance.pk)
        if current.owner_id != owner.pk:
            raise PermissionDenied
        reason = edit_block_reason(current)
        if reason:
            raise ItemError(reason)
        if "sharing_type" in form.changed_data and _has_pending_requests(current):
            raise ItemError("This item has pending requests, so its sharing type cannot be changed. "
                            "Reject them first or keep the current type.")

        old_image = current.image.name
        item = form.save()
        if old_image and old_image != item.image.name:
            _delete_file_after_commit(old_image)
    return item


def close_pending_requests(item_ids, exclude_request_id=None):
    """
    In items se jude pending requests band karta hai:
      - jo request in items ko *maang* rahi thi  -> rejected
      - jo request in items ko *offer* kar rahi thi -> cancelled
    Item delete/archive aur request accept dono yahi rule use karte hain.
    """
    pending = SharingRequest.objects.filter(status=SharingRequest.Status.PENDING)
    if exclude_request_id is not None:
        pending = pending.exclude(pk=exclude_request_id)
    rejected = pending.filter(item_id__in=item_ids).update(status=SharingRequest.Status.REJECTED)
    cancelled = pending.filter(offered_item_id__in=item_ids).update(status=SharingRequest.Status.CANCELLED)
    return rejected + cancelled


def remove_item(item_id, *, actor, force_archive=False):
    """
    Delete ya archive. Returns "deleted" ya "archived".

    - Item reserved/lent hai (active agreement) -> ItemError.
    - Kisi request mein kabhi use hua hai (history) -> archive (soft delete),
      taaki completed transactions ka record na toote.
    - Koi history nahi -> row aur image file dono delete.
    Admin (force_archive=True) hamesha archive karta hai, record bacha rehta hai.
    """
    with transaction.atomic():
        item = Item.objects.select_for_update().filter(pk=item_id).first()
        if item is None or item.is_archived:
            raise ItemError("This listing no longer exists.")
        if not actor.is_admin and item.owner_id != actor.pk:
            raise PermissionDenied
        if item.status in (Item.Status.RESERVED, Item.Status.LENT):
            raise ItemError("This item is part of an active sharing agreement. "
                            "Finish or cancel that agreement first.")

        has_history = SharingRequest.objects.filter(Q(item=item) | Q(offered_item=item)).exists()
        if has_history or force_archive:
            close_pending_requests([item.pk])
            item.is_archived = True
            item.save(update_fields=["is_archived", "updated_at"])
            return "archived"

        image_name = item.image.name
        item.delete()
        _delete_file_after_commit(image_name)
        return "deleted"
