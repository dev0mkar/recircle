from django.shortcuts import render
from django.views.decorators.cache import never_cache

from core.decorators import admin_required
from core.models import User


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
