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
from core.models import Category, User

ADMIN_PAGE_SIZE = 15


@never_cache
@admin_required
def admin_dashboard(request):
    users = User.objects.all()
    context = {
        "total_users": users.count(),
        "active_users": users.filter(is_active=True).count(),
        "admin_count": users.filter(is_admin=True).count(),
        "recent_users": users.order_by("-created_at")[:10],
    }
    return render(request, "dashboard/admin.html", context)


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
