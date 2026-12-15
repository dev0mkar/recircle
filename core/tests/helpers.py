"""Shared factories and base classes for ReCircle tests."""

import io

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from core.models import Category, Item, SharingRequest, User

PASSWORD = "Shelf-Lamp-42"


def make_user(username="asha", *, email=None, password=PASSWORD, **extra):
    return User.objects.create(
        name=extra.pop("name", username.title() + " Student"),
        username=username,
        email=email or f"{username}@college.edu",
        password_hash=make_password(password),
        **extra,
    )


def make_category(name="Books", **extra):
    category, _ = Category.objects.get_or_create(name=name, defaults=extra)
    return category


def make_item(owner, *, title="Engineering Maths", sharing_type=Item.SharingType.DONATE,
              category=None, **extra):
    return Item.objects.create(
        owner=owner,
        category=category or make_category(),
        title=title,
        description=extra.pop("description", "A useful resource."),
        sharing_type=sharing_type,
        condition=extra.pop("condition", Item.Condition.GOOD),
        **extra,
    )


def make_request(item, requester, **extra):
    return SharingRequest.objects.create(
        item=item, requester=requester, sharing_type=item.sharing_type, **extra,
    )


def image_file(name="photo.jpg", fmt="JPEG", size=(40, 30), color=(243, 183, 124)):
    """In-memory real image upload."""
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    content_type = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}[fmt]
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


class RcTestCase(TestCase):
    """Cache saaf (login throttle counters) + login helper."""

    def setUp(self):
        cache.clear()

    def login(self, user, client=None):
        client = client or self.client
        response = client.post(reverse("core:login"), {"identifier": user.username, "password": PASSWORD})
        assert response.status_code == 302, "login failed in test setup"
        return client

    def csrf_client(self, user):
        """Logged-in client jo CSRF token check karta hai (browser jaisa)."""
        from django.test import Client
        logged_in = self.login(user, Client())
        client = Client(enforce_csrf_checks=True)
        client.cookies = logged_in.cookies
        return client
