from django.shortcuts import render


def home(request):
    return render(request, "home.html")


# ---------------------------------------------------------------------------
# Authentication pages (UI only)
#
# TEMPORARY: custom authentication baad mein manually banega. Abhi POST par
# na database chhuaa jaata hai, na password kahin save hota hai. Sirf ek
# notice dikhta hai, aur password ke alawa bhare hue fields wapas form mein
# aa jaate hain.
# ---------------------------------------------------------------------------

AUTH_NOT_READY = "Accounts aren't live yet. We're still building this part of ReCircle."


def login_view(request):
    context = {}
    if request.method == "POST":
        context["identifier"] = request.POST.get("identifier", "").strip()
        context["notice"] = AUTH_NOT_READY
    return render(request, "auth/login.html", context)


def register_view(request):
    context = {}
    if request.method == "POST":
        context["full_name"] = request.POST.get("full_name", "").strip()
        context["username"] = request.POST.get("username", "").strip()
        context["email"] = request.POST.get("email", "").strip()
        context["notice"] = AUTH_NOT_READY
    return render(request, "auth/register.html", context)
