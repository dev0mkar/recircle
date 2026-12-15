"""
Student item management: My Items, add, edit, delete/archive.

IDOR protection: har item owner ke saath query hota hai
(get_object_or_404(Item, pk=..., owner=current_user)), isliye kisi aur ka
item id URL mein daalne par 404 milta hai.
"""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache

from core.decorators import login_required
from core.forms import ItemForm
from core.models import Item, SharingRequest
from core.services import item_service

MY_ITEMS_PAGE_SIZE = 10


def _own_item_or_404(request, item_id):
    return get_object_or_404(Item, pk=item_id, owner=request.current_user, is_archived=False)


@never_cache
@login_required
def my_items(request):
    status = request.GET.get("status", "")
    items = (
        Item.objects.filter(owner=request.current_user, is_archived=False)
        .select_related("category")
        .annotate(pending_count=Count(
            "requests", filter=Q(requests__status=SharingRequest.Status.PENDING),
        ))
        .order_by("-created_at")
    )
    if status in Item.Status.values:
        items = items.filter(status=status)

    page = Paginator(items, MY_ITEMS_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "items/my_items.html", {
        "page_obj": page,
        "status": status,
        "status_choices": Item.Status.choices,
    })


@never_cache
@login_required
def item_create(request):
    if request.method == "POST":
        form = ItemForm(request.POST, request.FILES)
        if form.is_valid():
            item = item_service.create_item(form, request.current_user)
            messages.success(request, f'"{item.title}" is now listed.')
            return redirect("core:item_detail", item_id=item.pk)
    else:
        form = ItemForm()
    return render(request, "items/form.html", {"form": form, "item": None})


@never_cache
@login_required
def item_edit(request, item_id):
    item = _own_item_or_404(request, item_id)
    reason = item_service.edit_block_reason(item)
    if reason:
        messages.error(request, reason)
        return redirect("core:item_detail", item_id=item.pk)

    if request.method == "POST":
        form = ItemForm(request.POST, request.FILES, instance=item)
        if form.is_valid():
            try:
                item_service.save_item_changes(form, request.current_user)
            except item_service.ItemError as error:
                form.add_error(None, str(error))
            else:
                messages.success(request, "Your listing was updated.")
                return redirect("core:item_detail", item_id=item.pk)
    else:
        form = ItemForm(instance=item)
    return render(request, "items/form.html", {"form": form, "item": item})


@never_cache
@login_required
def item_delete(request, item_id):
    """GET: confirmation page. POST: delete ya archive (CSRF protected)."""
    item = _own_item_or_404(request, item_id)
    if request.method == "POST":
        try:
            result = item_service.remove_item(item.pk, actor=request.current_user)
        except item_service.ItemError as error:
            messages.error(request, str(error))
            return redirect("core:item_detail", item_id=item.pk)
        if result == "deleted":
            messages.success(request, f'"{item.title}" was deleted.')
        else:
            messages.success(request, f'"{item.title}" was removed from your listings. '
                                      "Its sharing history is kept.")
        return redirect("core:my_items")

    return render(request, "items/confirm_delete.html", {
        "item": item,
        "block_reason": item.status in (Item.Status.RESERVED, Item.Status.LENT),
    })
