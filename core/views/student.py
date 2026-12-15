from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from core.decorators import login_required


@never_cache
@login_required
def dashboard(request):
    if request.current_user.is_admin:
        return redirect("core:admin_dashboard")
    return render(request, "dashboard/student.html")
