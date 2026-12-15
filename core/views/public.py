from django.http import Http404
from django.shortcuts import get_object_or_404, render

from core.models import Item


def home(request):
    return render(request, "home.html")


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
