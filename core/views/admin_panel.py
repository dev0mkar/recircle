"""
Custom admin panel. Har view @admin_required se protected hai: guest ko login
page, student ko 403. Django ka built-in /admin/ primary interface nahi hai.
"""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from core.decorators import admin_required
from core.forms import CategoryForm
from core.models import Category, Item, SharingRequest, User
from core.services import admin_service, dashboard_service, item_service
from core.services.sharing_service import overdue_loans
from core.utils import safe_next_url

ADMIN_PAGE_SIZE = 15
REQUEST_RELATED = ("item", "item__owner", "item__category", "requester", "offered_item")


@never_cache
@admin_required
def admin_dashboard(request):
    return render(request, "dashboard/admin.html", {
        "stats": dashboard_service.admin_stats(),
        "recent_users": User.objects.order_by("-created_at")[:5],
        "recent_items": Item.objects.select_related("owner", "category").order_by("-created_at")[:5],
        "recent_requests": SharingRequest.objects.select_related(*REQUEST_RELATED).order_by("-updated_at")[:8],
    })


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

@never_cache
@admin_required
def user_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    role = request.GET.get("role", "")

    # password_hash kabhi template tak nahi jaata: only() se column hi nahi aata.
    users = User.objects.only("user_id", "name", "username", "email", "is_admin", "is_active", "created_at") \
        .annotate(item_count=Count("items", filter=Q(items__is_archived=False), distinct=True)) \
        .order_by("-created_at")
    if query:
        users = users.filter(Q(name__icontains=query) | Q(username__icontains=query) | Q(email__icontains=query))
    if status == "active":
        users = users.filter(is_active=True)
    elif status == "inactive":
        users = users.filter(is_active=False)
    if role == "admin":
        users = users.filter(is_admin=True)
    elif role == "student":
        users = users.filter(is_admin=False)

    page = Paginator(users, ADMIN_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "admin/users.html", {"page_obj": page, "query": query, "status": status, "role": role})


@never_cache
@admin_required
def user_detail(request, user_id):
    member = get_object_or_404(
        User.objects.only("user_id", "name", "username", "email", "is_admin", "is_active", "created_at", "updated_at"),
        pk=user_id,
    )
    return render(request, "admin/user_detail.html", {
        "member": member,
        "stats": dashboard_service.student_stats(member),
        "items": member.items.select_related("category").order_by("-created_at")[:10],
        "requests": SharingRequest.objects.filter(Q(requester=member) | Q(item__owner=member))
                                          .select_related(*REQUEST_RELATED).order_by("-created_at")[:10],
    })


@require_POST
@admin_required
def user_toggle_active(request, user_id):
    member = get_object_or_404(User, pk=user_id)
    try:
        member = admin_service.set_user_active(
            actor=request.current_user, user_id=member.pk, active=not member.is_active,
        )
    except admin_service.AdminActionError as error:
        messages.error(request, str(error))
    else:
        state = "activated" if member.is_active else "deactivated"
        messages.success(request, f'"{member.username}" was {state}.')
    next_url = safe_next_url(request)
    if next_url:
        return redirect(next_url)
    return redirect("core:admin_user_detail", user_id=member.pk)


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------

@never_cache
@admin_required
def item_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    sharing_type = request.GET.get("sharing_type", "")
    category = request.GET.get("category", "")
    archived = request.GET.get("archived", "")

    items = Item.objects.select_related("owner", "category").order_by("-created_at")
    if query:
        items = items.filter(Q(title__icontains=query) | Q(description__icontains=query)
                             | Q(owner__username__icontains=query) | Q(owner__name__icontains=query))
    if status in Item.Status.values:
        items = items.filter(status=status)
    if sharing_type in Item.SharingType.values:
        items = items.filter(sharing_type=sharing_type)
    if category.isdigit():
        items = items.filter(category_id=int(category))
    if archived == "yes":
        items = items.filter(is_archived=True)
    elif archived != "all":
        items = items.filter(is_archived=False)

    page = Paginator(items, ADMIN_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "admin/items.html", {
        "page_obj": page,
        "query": query, "status": status, "sharing_type": sharing_type,
        "category": category, "archived": archived,
        "status_choices": Item.Status.choices,
        "type_choices": Item.SharingType.choices,
        "categories": Category.objects.order_by("name"),
    })


@require_POST
@admin_required
def item_archive(request, item_id):
    """Admin listing hataata hai: hamesha archive (record bachta hai), active agreement ho to blocked."""
    item = get_object_or_404(Item, pk=item_id)
    try:
        item_service.remove_item(item.pk, actor=request.current_user, force_archive=True)
    except item_service.ItemError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f'"{item.title}" was removed from ReCircle. Its history is kept.')
    return redirect(safe_next_url(request) or "core:admin_items")


# ---------------------------------------------------------------------------
# Sharing requests (read-only monitoring)
# ---------------------------------------------------------------------------

@never_cache
@admin_required
def request_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    sharing_type = request.GET.get("sharing_type", "")
    overdue = request.GET.get("overdue", "")

    requests_qs = SharingRequest.objects.select_related(*REQUEST_RELATED).order_by("-created_at")
    if query:
        requests_qs = requests_qs.filter(Q(item__title__icontains=query)
                                         | Q(requester__username__icontains=query)
                                         | Q(item__owner__username__icontains=query))
    if status in SharingRequest.Status.values:
        requests_qs = requests_qs.filter(status=status)
    if sharing_type in Item.SharingType.values:
        requests_qs = requests_qs.filter(sharing_type=sharing_type)
    if overdue == "yes":
        requests_qs = requests_qs.filter(pk__in=overdue_loans().values("pk"))

    page = Paginator(requests_qs, ADMIN_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "admin/requests.html", {
        "page_obj": page,
        "query": query, "status": status, "sharing_type": sharing_type, "overdue": overdue,
        "status_choices": SharingRequest.Status.choices,
        "type_choices": Item.SharingType.choices,
    })


@never_cache
@admin_required
def request_detail(request, request_id):
    sharing_request = get_object_or_404(SharingRequest.objects.select_related(*REQUEST_RELATED), pk=request_id)
    return render(request, "admin/request_detail.html", {"req": sharing_request})


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

@never_cache
@admin_required
def reports(request):
    return render(request, "admin/reports.html", admin_service.build_reports())


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

@never_cache
@admin_required
def category_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")

    categories = Category.objects.annotate(item_count=Count("items")).order_by("name")
    if query:
        categories = categories.filter(Q(name__icontains=query) | Q(description__icontains=query))
    if status == "active":
        categories = categories.filter(is_active=True)
    elif status == "inactive":
        categories = categories.filter(is_active=False)

    page = Paginator(categories, ADMIN_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "admin/categories.html", {
        "page_obj": page,
        "query": query,
        "status": status,
    })


@never_cache
@admin_required
def category_create(request):
    form = CategoryForm(request.POST or None, initial={"is_active": True})
    if request.method == "POST" and form.is_valid():
        category = form.save()
        messages.success(request, f'Category "{category.name}" was created.')
        return redirect("core:admin_categories")
    return render(request, "admin/category_form.html", {"form": form, "category": None})


@never_cache
@admin_required
def category_edit(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f'Category "{category.name}" was updated.')
        return redirect("core:admin_categories")
    return render(request, "admin/category_form.html", {"form": form, "category": category})


@require_POST
@admin_required
def category_toggle(request, category_id):
    """
    Activate/deactivate. Categories kabhi delete nahi hoti: items PROTECT
    foreign key se judi hain. Inactive category naye items mein select nahi hoti,
    lekin purane items apni category rakhte hain.
    """
    category = get_object_or_404(Category, pk=category_id)
    category.is_active = not category.is_active
    category.save(update_fields=["is_active", "updated_at"])
    state = "activated" if category.is_active else "deactivated"
    messages.success(request, f'Category "{category.name}" was {state}.')
    return redirect("core:admin_categories")
