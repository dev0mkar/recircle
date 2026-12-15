from django.test import RequestFactory, override_settings
from django.urls import reverse

from core.services.auth_service import get_client_ip

from .helpers import RcTestCase, make_item, make_user


class ClientIpTests(RcTestCase):
    def request(self, forwarded=None):
        extra = {"REMOTE_ADDR": "127.0.0.1"}
        if forwarded is not None:
            extra["HTTP_X_FORWARDED_FOR"] = forwarded
        return RequestFactory().get("/", **extra)

    def test_header_ignored_by_default(self):
        self.assertEqual(get_client_ip(self.request("203.0.113.9")), "127.0.0.1")

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_one_trusted_proxy_uses_last_entry(self):
        # Client spoofed "1.1.1.1"; Nginx appended the real address at the end.
        self.assertEqual(get_client_ip(self.request("1.1.1.1, 198.51.100.20")), "198.51.100.20")

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_missing_header_falls_back_to_remote_addr(self):
        self.assertEqual(get_client_ip(self.request()), "127.0.0.1")


class SecurityHeaderTests(RcTestCase):
    def test_headers_present(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Referrer-Policy"], "same-origin")

    def test_session_cookie_is_httponly(self):
        make_user("asha")
        response = self.client.post(reverse("core:login"), {"identifier": "asha", "password": "Shelf-Lamp-42"})
        self.assertTrue(response.cookies["sessionid"]["httponly"])

    def test_logged_in_pages_are_not_cached(self):
        self.login(make_user("asha"))
        for name in ("core:dashboard", "core:my_items", "core:profile", "core:sent_requests"):
            self.assertIn("no-cache", self.client.get(reverse(name))["Cache-Control"], name)


class XssTests(RcTestCase):
    def test_item_text_is_escaped(self):
        owner = make_user("owner", name="<b>Owner</b>")
        item = make_item(owner, title="<script>alert(1)</script>", description="<img src=x onerror=alert(1)>")
        for url in (reverse("core:item_detail", args=[item.pk]), reverse("core:explore")):
            response = self.client.get(url)
            self.assertNotContains(response, "<script>alert(1)</script>")
            self.assertNotContains(response, "<img src=x onerror")
            self.assertNotContains(response, "<b>Owner</b>")
