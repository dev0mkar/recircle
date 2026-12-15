"""
Sharing request pages and actions.

Har state-changing action POST + CSRF se hota hai aur business rules
sharing_service mein check hote hain. View sirf:
  - user ko login karwata hai,
  - service function call karta hai,
  - result ko message + redirect mein badalta hai.
"""

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.decorators import login_required
from core.forms import SharingRequestForm
from core.models import Item, SharingRequest
from core.services import sharing_service
from core.utils import safe_next_url
from core.views.public import item_detail_context

PAGE_SIZE = 10


@never_cache
@login_required
def request_create(request, item_id):
    """
    POST: request banao. GET (jaise login ke baad ?next= se yahan aaye) par
    item page par wapas bhej do, jahan form hai.
    """
    item = get_object_or_404(Item.objects.select_related("owner", "category"), pk=item_id)
    if request.method != "POST":
        return redirect("core:item_detail", item_id=item.pk)

    user = request.current_user
    form = SharingRequestForm(request.POST, item=item, requester=user)
    if form.is_valid():
        offered = form.cleaned_data.get("offered_item")
        try:
            sharing_request = sharing_service.create_request(
                requester=user,
                item_id=item.pk,
                message=form.cleaned_data.get("message", ""),
                return_date=form.cleaned_data.get("return_date"),
                offered_item_id=offered.pk if offered else None,
            )
        except sharing_service.SharingError as error:
            messages.error(request, str(error))
            return redirect("core:item_detail", item_id=item.pk)
        messages.success(request, "Your request was sent. The owner will be able to accept or reject it.")
        return redirect("core:request_detail", request_id=sharing_request.pk)

    # Form errors: item page form ke saath dobara dikhao
    context = item_detail_context(request, item)
    context["request_form"] = form
    return render(request, "items/detail.html", context, status=400)


def _request_list(request, queryset, *, title, is_sent):
    status = request.GET.get("status", "")
    if status in SharingRequest.Status.values:
        queryset = queryset.filter(status=status)
    queryset = queryset.select_related(
        "item", "item__owner", "item__category", "requester", "offered_item",
    ).order_by("-created_at")
    page = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))
    for sharing_request in page:
        sharing_request.actions = sharing_service.available_actions(sharing_request, request.current_user)
    return render(request, "requests/list.html", {
        "page_obj": page,
        "status": status,
        "status_choices": SharingRequest.Status.choices,
        "list_title": title,
        "is_sent": is_sent,
    })


@never_cache
@login_required
def sent_requests(request):
    queryset = SharingRequest.objects.filter(requester=request.current_user)
    return _request_list(request, queryset, title="My requests", is_sent=True)


@never_cache
@login_required
def received_requests(request):
    queryset = SharingRequest.objects.filter(item__owner=request.current_user)
    return _request_list(request, queryset, title="Received requests", is_sent=False)


@never_cache
@login_required
def request_detail(request, request_id):
    """Sirf dono participants (requester aur item owner) dekh sakte hain; baaki sab ko 404."""
    sharing_request = get_object_or_404(
        sharing_service.requests_for_participant(request.current_user)
        .select_related("item", "item__owner", "item__category", "requester", "offered_item"),
        pk=request_id,
    )
    return render(request, "requests/detail.html", {
        "req": sharing_request,
        "actions": sharing_service.available_actions(sharing_request, request.current_user),
        "is_owner": sharing_request.item.owner_id == request.current_user.pk,
    })


# ---------------------------------------------------------------------------
# State-changing actions (POST only)
# ---------------------------------------------------------------------------

def _run_action(request, request_id, action, success_message):
    try:
        action(request_id=request_id)
    except SharingRequest.DoesNotExist:
        raise Http404
    except sharing_service.SharingError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success_message)
    # List page se action hua ho to wahi wapas jao (sirf apni site ka URL).
    next_url = safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect("core:request_detail", request_id=request_id)


@require_POST
@login_required
def request_accept(request, request_id):
    user = request.current_user
    return _run_action(
        request, request_id,
        lambda request_id: sharing_service.accept_request(owner=user, request_id=request_id),
        "Request accepted. The item is now reserved. Confirm the handover once you have given it.",
    )


@require_POST
@login_required
def request_reject(request, request_id):
    user = request.current_user
    return _run_action(
        request, request_id,
        lambda request_id: sharing_service.reject_request(owner=user, request_id=request_id),
        "Request rejected.",
    )


@require_POST
@login_required
def request_cancel(request, request_id):
    user = request.current_user
    return _run_action(
        request, request_id,
        lambda request_id: sharing_service.cancel_request(user=user, request_id=request_id),
        "Request cancelled.",
    )


@require_POST
@login_required
def request_handover(request, request_id):
    user = request.current_user
    return _run_action(
        request, request_id,
        lambda request_id: sharing_service.confirm_handover(owner=user, request_id=request_id),
        "Handover confirmed.",
    )


@require_POST
@login_required
def request_return(request, request_id):
    user = request.current_user
    return _run_action(
        request, request_id,
        lambda request_id: sharing_service.confirm_return(owner=user, request_id=request_id),
        "Return confirmed. The item is available again.",
    )
