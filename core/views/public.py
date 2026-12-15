from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from core.forms import ExploreFilterForm, SharingRequestForm
from core.models import Item, SharingRequest
from core.services import item_service

EXPLORE_PAGE_SIZE = 12


def home(request):
    return render(request, "home.html")


def explore(request):
    """Public page: koi bhi available items browse kar sakta hai (login zaroori nahi)."""
    form = ExploreFilterForm(request.GET)
    items = item_service.search_available_items(
        query=form.value("q"),
        category=form.value("category"),
        sharing_type=form.value("sharing_type"),
        condition=form.value("condition"),
        sort=form.value("sort") or "newest",
    )
    page = Paginator(items, EXPLORE_PAGE_SIZE).get_page(request.GET.get("page"))
    has_filters = any(request.GET.get(key) for key in ("q", "category", "sharing_type", "condition", "sort"))
    return render(request, "items/explore.html", {
        "form": form,
        "page_obj": page,
        "has_filters": has_filters,
    })


REQUEST_BUTTON_LABELS = {
    Item.SharingType.DONATE: "Request donation",
    Item.SharingType.EXCHANGE: "Request exchange",
    Item.SharingType.LEND: "Request to borrow",
}


def item_detail_context(request, item):
    """
    Item page ka context. Request button kab dikhe, ye yahan decide hota hai
    (UI ke liye). Same rules sharing_service.create_request backend par bhi
    dobara check karta hai.
    """
    viewer = request.current_user
    is_owner = viewer is not None and item.owner_id == viewer.pk
    context = {
        "item": item,
        "is_owner": is_owner,
        "request_label": REQUEST_BUTTON_LABELS[item.sharing_type],
        "request_form": None,
        "active_request": None,
        "request_block": None,
        "pending_count": 0,
    }

    if is_owner:
        context["pending_count"] = item.requests.filter(status=SharingRequest.Status.PENDING).count()
        return context
    if viewer is None:
        return context  # template "log in to request" dikhata hai
    if viewer.is_admin:
        context["request_block"] = "Administrator accounts cannot request items."
        return context

    context["active_request"] = SharingRequest.objects.filter(
        item=item, requester=viewer, status__in=SharingRequest.ACTIVE_STATUSES,
    ).first()
    if context["active_request"]:
        return context
    if not item.is_requestable:
        context["request_block"] = "This item is not available right now."
        return context

    form = SharingRequestForm(item=item, requester=viewer)
    if item.sharing_type == Item.SharingType.EXCHANGE and not form.fields["offered_item"].queryset.exists():
        context["request_block"] = ("To request an exchange you need one of your own available items "
                                    "listed with the sharing type 'Exchange'.")
        context["needs_exchange_item"] = True
        return context
    context["request_form"] = form
    return context


def item_detail(request, item_id):
    """
    Public item page. Archived ya deactivated owner ke items sirf owner aur
    admin dekh sakte hain; baaki sab ke liye 404.
    """
    item = get_object_or_404(Item.objects.select_related("owner", "category"), pk=item_id)
    viewer = request.current_user
    is_owner = viewer is not None and item.owner_id == viewer.pk
    is_admin = viewer is not None and viewer.is_admin
    if (item.is_archived or not item.owner.is_active) and not (is_owner or is_admin):
        raise Http404

    return render(request, "items/detail.html", item_detail_context(request, item))
