"""Small helpers shared by several views."""

from django.utils.http import url_has_allowed_host_and_scheme


def safe_next_url(request):
    """?next= sirf apni hi site ka URL ho to use karo (open redirect se bachav)."""
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ""
