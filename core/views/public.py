from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from core.forms import ExploreFilterForm
from core.models import Item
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

    return render(request, "items/detail.html", {
        "item": item,
        "is_owner": is_owner,
    })
