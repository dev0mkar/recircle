from django.test import RequestFactory
from django.urls import reverse
from django.views.defaults import server_error

from .helpers import RcTestCase, make_user


class ErrorPageTests(RcTestCase):
    def test_custom_404(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "couldn't find that page", status_code=404)

    def test_custom_403_for_student_on_admin_page(self):
        self.login(make_user("stu"))
        response = self.client.get(reverse("core:admin_users"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")
        self.assertContains(response, "Go to dashboard", status_code=403)

    def test_custom_500_renders_without_request_context(self):
        response = server_error(RequestFactory().get("/"))
        self.assertEqual(response.status_code, 500)
        self.assertIn(b"Something went wrong on our side", response.content)


class NavigationSmokeTests(RcTestCase):
    """Har sidebar/navbar link ek working page kholta ho (koi broken link nahi)."""

    def links_ok(self, user):
        self.login(user)
        response = self.client.get(reverse("core:dashboard"), follow=True)
        import re
        hrefs = set(re.findall(r'href="(/[^"#]*)"', response.content.decode()))
        hrefs = {h for h in hrefs if not h.startswith("/static/") and not h.startswith("/media/")}
        self.assertTrue(hrefs)
        for href in sorted(hrefs):
            status = self.client.get(href).status_code
            self.assertIn(status, (200, 302), href)

    def test_student_links(self):
        self.links_ok(make_user("stu"))

    def test_admin_links(self):
        self.links_ok(make_user("boss", is_admin=True))
