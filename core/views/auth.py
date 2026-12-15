from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from core.decorators import guest_only
from core.forms import LoginForm, RegistrationForm
from core.services import auth_service


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def _safe_next_url(request):
    """?next= sirf apni hi site ka URL ho to use karo (open redirect se bachav)."""
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ""


@sensitive_post_parameters("password")
@never_cache
@guest_only
def login_view(request):
    if request.method == "POST":
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            auth_service.login_user(request, form.user)
            return redirect(_safe_next_url(request) or "core:dashboard")
    else:
        form = LoginForm(request)

    return render(request, "auth/login.html", {
        "form": form,
        "next": _safe_next_url(request),
    })


@sensitive_post_parameters("password", "confirm_password")
@never_cache
@guest_only
def register_view(request):
    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                user = auth_service.register_user(
                    name=data["name"],
                    username=data["username"],
                    email=data["email"],
                    password=data["password"],
                )
            except auth_service.DuplicateUserError:
                form.add_error(None, "That username or email was just taken. Please try another.")
            else:
                auth_service.login_user(request, user)
                messages.success(request, f"Welcome to ReCircle, {user.name}!")
                return redirect("core:dashboard")
    else:
        form = RegistrationForm()

    return render(request, "auth/register.html", {"form": form})


@require_POST
def logout_view(request):
    auth_service.logout_user(request)
    messages.info(request, "You have been logged out.")
    return redirect("core:home")
