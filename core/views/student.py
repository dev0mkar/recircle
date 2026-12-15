from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from core.decorators import login_required
from core.forms import PasswordChangeForm, ProfileForm
from core.models import User
from core.services import auth_service, dashboard_service


@never_cache
@login_required
def dashboard(request):
    if request.current_user.is_admin:
        return redirect("core:admin_dashboard")
    context = {"stats": dashboard_service.student_stats(request.current_user)}
    context.update(dashboard_service.student_activity(request.current_user))
    return render(request, "dashboard/student.html", context)


def _profile_page(request, profile_form=None, password_form=None, status=200):
    user = request.current_user
    stats = None if user.is_admin else dashboard_service.student_stats(user)
    return render(request, "profile/profile.html", {
        # Form ko DB se fresh copy do: invalid data current_user (navbar) ko na badle.
        "profile_form": profile_form or ProfileForm(instance=User.objects.get(pk=user.pk)),
        "password_form": password_form or PasswordChangeForm(user),
        "stats": stats,
    }, status=status)


@never_cache
@login_required
def profile(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=User.objects.get(pk=request.current_user.pk))
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile was updated.")
            return redirect("core:profile")
        return _profile_page(request, profile_form=form, status=400)
    return _profile_page(request)


@sensitive_post_parameters("current_password", "new_password", "confirm_new_password")
@never_cache
@require_POST
@login_required
def password_change(request):
    user = User.objects.get(pk=request.current_user.pk)
    form = PasswordChangeForm(user, request.POST)
    if form.is_valid():
        auth_service.change_password(request, user, form.cleaned_data["new_password"])
        messages.success(request, "Your password was changed. Other devices have been signed out.")
        return redirect("core:profile")
    return _profile_page(request, password_form=form, status=400)
