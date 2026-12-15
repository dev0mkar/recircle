from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse


def login_required(view_func):
    """Login nahi hai to login page par bhejo (wapas aane ke liye ?next= ke saath)."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.current_user is None:
            return redirect_to_login(request.get_full_path(), reverse("core:login"))
        return view_func(request, *args, **kwargs)

    return wrapper


def admin_required(view_func):
    """Sirf admins ke liye. Logged-in student ko 403 milta hai."""

    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.current_user.is_admin:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapper


def guest_only(view_func):
    """Login/Register pages: pehle se logged-in user ko dashboard par bhej do."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.current_user is not None:
            return redirect("core:dashboard")
        return view_func(request, *args, **kwargs)

    return wrapper
