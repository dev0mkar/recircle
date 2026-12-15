from core.services.auth_service import get_session_user


class CurrentUserMiddleware:
    """
    Har request par `request.current_user` set karta hai:
    logged-in ho to custom User object, warna None.

    Note: `request.user` Django admin ke liye chhod diya hai (wo Django ke
    apne auth system ka user hai), isliye hum alag naam use karte hain.
    Settings mein SessionMiddleware ke baad lagna zaroori hai.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.current_user = get_session_user(request)
        return self.get_response(request)
