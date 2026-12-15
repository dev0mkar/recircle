import io
import os
import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from core.models import Category, Item, SharingRequest

from .helpers import RcTestCase, image_file, make_category, make_item, make_request, make_user

TEMP_MEDIA = tempfile.mkdtemp(prefix="recircle-test-media-")


def item_data(**overrides):
    data = {
        "title": "Data Structures in C",
        "category": Category.objects.get(name="Books").pk,
        "description": "Second edition, a few highlighted pages.",
        "condition": "good",
        "sharing_type": "donate",
    }
    data.update(overrides)
    return data


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ItemTestBase(RcTestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.owner = make_user("owner")
        self.other = make_user("other")


class ItemCreateTests(ItemTestBase):
    def test_guest_redirected_to_login(self):
        response = self.client.get(reverse("core:item_create"))
        self.assertTrue(response.url.startswith(reverse("core:login")))

    def test_create_assigns_owner_and_available_status(self):
        self.login(self.owner)
        response = self.client.post(reverse("core:item_create"), item_data())
        item = Item.objects.get(title="Data Structures in C")
        self.assertRedirects(response, reverse("core:item_detail", args=[item.pk]))
        self.assertEqual(item.owner, self.owner)
        self.assertEqual(item.status, Item.Status.AVAILABLE)
        self.assertFalse(item.image)

    def test_owner_status_and_archive_cannot_be_submitted(self):
        self.login(self.owner)
        self.client.post(reverse("core:item_create"), item_data(
            owner=self.other.pk, status="given", is_archived="on",
        ))
        item = Item.objects.get()
        self.assertEqual(item.owner, self.owner)
        self.assertEqual(item.status, Item.Status.AVAILABLE)
        self.assertFalse(item.is_archived)

    def test_inactive_category_not_selectable(self):
        Category.objects.filter(name="Bags").update(is_active=False)
        self.login(self.owner)
        bags = Category.objects.get(name="Bags")
        response = self.client.get(reverse("core:item_create"))
        self.assertNotContains(response, f'value="{bags.pk}"')
        response = self.client.post(reverse("core:item_create"), item_data(category=bags.pk))
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(Item.objects.exists())

    def test_validation_errors(self):
        self.login(self.owner)
        response = self.client.post(reverse("core:item_create"), item_data(
            title="ab", description="short", sharing_type="sell", condition="broken",
        ))
        self.assertContains(response, "at least 3 characters")
        self.assertContains(response, "at least 10 characters")
        self.assertEqual(response.context["form"].errors.keys(), {"title", "description", "sharing_type", "condition"})
        self.assertFalse(Item.objects.exists())

    def test_csrf_enforced(self):
        from django.test import Client
        client = self.csrf_client(self.owner)
        self.assertEqual(client.post(reverse("core:item_create"), item_data()).status_code, 403)


class ImageUploadTests(ItemTestBase):
    def setUp(self):
        super().setUp()
        self.login(self.owner)

    def post_image(self, upload):
        return self.client.post(reverse("core:item_create"), {**item_data(), "image": upload})

    def test_valid_png_saved_with_random_name_and_real_extension(self):
        self.post_image(image_file("../../evil name.jpg", fmt="PNG"))
        item = Item.objects.get()
        name = item.image.name
        self.assertTrue(name.startswith("items/"))
        self.assertTrue(name.endswith(".png"), name)
        self.assertNotIn("evil", name)
        self.assertTrue(Path(TEMP_MEDIA, name).exists())

    def test_webp_and_jpeg_allowed(self):
        self.post_image(image_file("a.webp", fmt="WEBP"))
        self.post_image(image_file("b.jpg", fmt="JPEG"))
        self.assertEqual(Item.objects.count(), 2)

    def test_non_image_with_image_extension_rejected(self):
        fake = SimpleUploadedFile("photo.jpg", b"<?php echo 'hi'; ?>", content_type="image/jpeg")
        response = self.post_image(fake)
        self.assertContains(response, "Upload a valid image")
        self.assertFalse(Item.objects.exists())

    def test_gif_rejected(self):
        response = self.post_image(image_file("anim.gif", fmt="GIF"))
        self.assertContains(response, "Only JPG, PNG and WEBP")
        self.assertFalse(Item.objects.exists())

    def test_file_over_5mb_rejected(self):
        # Random noise compress nahi hota, isliye PNG sach mein ~5.5 MB ka banta hai.
        noise = Image.frombytes("RGB", (1400, 1350), os.urandom(1400 * 1350 * 3))
        buffer = io.BytesIO()
        noise.save(buffer, format="PNG", compress_level=0)
        self.assertGreater(len(buffer.getvalue()), 5 * 1024 * 1024)
        upload = SimpleUploadedFile("big.png", buffer.getvalue(), content_type="image/png")
        response = self.post_image(upload)
        self.assertContains(response, "5 MB or smaller")
        self.assertFalse(Item.objects.exists())

    def test_replacing_image_deletes_old_file(self):
        self.post_image(image_file("one.png", fmt="PNG"))
        item = Item.objects.get()
        old_path = Path(TEMP_MEDIA, item.image.name)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("core:item_edit", args=[item.pk]),
                             {**item_data(), "image": image_file("two.jpg")})
        item.refresh_from_db()
        self.assertTrue(item.image.name.endswith(".jpg"))
        self.assertFalse(old_path.exists())


class MyItemsTests(ItemTestBase):
    def test_lists_only_own_non_archived_items(self):
        make_item(self.owner, title="Mine visible")
        make_item(self.owner, title="Mine archived", is_archived=True)
        make_item(self.other, title="Not mine")
        self.login(self.owner)
        response = self.client.get(reverse("core:my_items"))
        self.assertContains(response, "Mine visible")
        self.assertNotContains(response, "Mine archived")
        self.assertNotContains(response, "Not mine")

    def test_empty_state(self):
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("core:my_items")), "You haven't listed anything yet")

    def test_pagination(self):
        for number in range(12):
            make_item(self.owner, title=f"Item {number:02d}")
        self.login(self.owner)
        first = self.client.get(reverse("core:my_items"))
        self.assertEqual(len(first.context["page_obj"].object_list), 10)
        second = self.client.get(reverse("core:my_items"), {"page": 2})
        self.assertEqual(len(second.context["page_obj"].object_list), 2)
        # Out-of-range / garbage page numbers fall back safely
        self.assertEqual(self.client.get(reverse("core:my_items"), {"page": "abc"}).status_code, 200)

    def test_status_filter(self):
        make_item(self.owner, title="Free one")
        make_item(self.owner, title="Lent one", status=Item.Status.LENT)
        self.login(self.owner)
        response = self.client.get(reverse("core:my_items"), {"status": "lent"})
        self.assertContains(response, "Lent one")
        self.assertNotContains(response, "Free one")


class OwnershipTests(ItemTestBase):
    """IDOR: dusre student ka item edit/delete nahi ho sakta."""

    def setUp(self):
        super().setUp()
        self.item = make_item(self.owner, title="Owner's calculator")
        self.login(self.other)

    def test_other_user_cannot_edit(self):
        self.assertEqual(self.client.get(reverse("core:item_edit", args=[self.item.pk])).status_code, 404)
        response = self.client.post(reverse("core:item_edit", args=[self.item.pk]), item_data(title="Hacked"))
        self.assertEqual(response.status_code, 404)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "Owner's calculator")

    def test_other_user_cannot_delete(self):
        self.assertEqual(self.client.post(reverse("core:item_delete", args=[self.item.pk])).status_code, 404)
        self.assertTrue(Item.objects.filter(pk=self.item.pk, is_archived=False).exists())

    def test_service_rejects_wrong_owner_even_if_view_bypassed(self):
        from django.core.exceptions import PermissionDenied
        from core.services import item_service
        with self.assertRaises(PermissionDenied):
            item_service.remove_item(self.item.pk, actor=self.other)


class ItemEditTests(ItemTestBase):
    def setUp(self):
        super().setUp()
        self.item = make_item(self.owner, title="Old title")
        self.login(self.owner)

    def test_owner_can_edit(self):
        response = self.client.post(reverse("core:item_edit", args=[self.item.pk]),
                                    item_data(title="New title", sharing_type="lend"))
        self.assertRedirects(response, reverse("core:item_detail", args=[self.item.pk]))
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "New title")
        self.assertEqual(self.item.sharing_type, "lend")

    def test_cannot_edit_reserved_or_lent_item(self):
        for status in (Item.Status.RESERVED, Item.Status.LENT, Item.Status.GIVEN):
            Item.objects.filter(pk=self.item.pk).update(status=status)
            response = self.client.post(reverse("core:item_edit", args=[self.item.pk]), item_data(title="Changed"))
            self.assertRedirects(response, reverse("core:item_detail", args=[self.item.pk]))
            self.item.refresh_from_db()
            self.assertEqual(self.item.title, "Old title")

    def test_cannot_change_sharing_type_with_pending_requests(self):
        make_request(self.item, self.other)
        response = self.client.post(reverse("core:item_edit", args=[self.item.pk]), item_data(sharing_type="lend"))
        self.assertContains(response, "sharing type cannot be changed")
        self.item.refresh_from_db()
        self.assertEqual(self.item.sharing_type, "donate")

    def test_can_change_other_fields_with_pending_requests(self):
        make_request(self.item, self.other)
        self.client.post(reverse("core:item_edit", args=[self.item.pk]), item_data(title="Better title"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "Better title")

    def test_edit_keeps_inactive_current_category(self):
        bags = make_category("Bags")
        Item.objects.filter(pk=self.item.pk).update(category=bags)
        Category.objects.filter(pk=bags.pk).update(is_active=False)
        response = self.client.post(reverse("core:item_edit", args=[self.item.pk]),
                                    item_data(category=bags.pk, title="Still a bag"))
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, "Still a bag")


class ItemDeleteTests(ItemTestBase):
    def setUp(self):
        super().setUp()
        self.item = make_item(self.owner)
        self.login(self.owner)

    def test_get_shows_confirmation_and_does_not_delete(self):
        response = self.client.get(reverse("core:item_delete", args=[self.item.pk]))
        self.assertContains(response, "Yes, delete")
        self.assertTrue(Item.objects.filter(pk=self.item.pk).exists())

    def test_item_without_history_is_deleted(self):
        response = self.client.post(reverse("core:item_delete", args=[self.item.pk]))
        self.assertRedirects(response, reverse("core:my_items"))
        self.assertFalse(Item.objects.filter(pk=self.item.pk).exists())

    def test_item_with_history_is_archived_and_pending_requests_closed(self):
        pending = make_request(self.item, self.other)
        old = make_request(self.item, make_user("third"), status=SharingRequest.Status.REJECTED)
        self.client.post(reverse("core:item_delete", args=[self.item.pk]))
        self.item.refresh_from_db()
        pending.refresh_from_db()
        old.refresh_from_db()
        self.assertTrue(self.item.is_archived)
        self.assertEqual(pending.status, SharingRequest.Status.REJECTED)
        self.assertEqual(old.status, SharingRequest.Status.REJECTED)

    def test_offered_item_archive_cancels_exchange_offer(self):
        target = make_item(self.other, title="Target", sharing_type=Item.SharingType.EXCHANGE)
        Item.objects.filter(pk=self.item.pk).update(sharing_type=Item.SharingType.EXCHANGE)
        offer = SharingRequest.objects.create(item=target, requester=self.owner, sharing_type="exchange",
                                              offered_item=self.item)
        self.client.post(reverse("core:item_delete", args=[self.item.pk]))
        offer.refresh_from_db()
        self.assertEqual(offer.status, SharingRequest.Status.CANCELLED)

    def test_reserved_and_lent_items_cannot_be_deleted(self):
        for status in (Item.Status.RESERVED, Item.Status.LENT):
            Item.objects.filter(pk=self.item.pk).update(status=status)
            self.client.post(reverse("core:item_delete", args=[self.item.pk]))
            self.item.refresh_from_db()
            self.assertFalse(self.item.is_archived)

    def test_archived_item_hidden_from_public_but_visible_to_owner(self):
        make_request(self.item, self.other, status=SharingRequest.Status.REJECTED)
        self.client.post(reverse("core:item_delete", args=[self.item.pk]))
        self.assertEqual(self.client.get(reverse("core:item_detail", args=[self.item.pk])).status_code, 200)
        self.client.post(reverse("core:logout"))
        self.assertEqual(self.client.get(reverse("core:item_detail", args=[self.item.pk])).status_code, 404)

    def test_delete_requires_csrf(self):
        from django.test import Client
        client = self.csrf_client(self.owner)
        self.assertEqual(client.post(reverse("core:item_delete", args=[self.item.pk])).status_code, 403)
        self.assertTrue(Item.objects.filter(pk=self.item.pk).exists())


class ItemDetailTests(ItemTestBase):
    def test_public_detail_does_not_leak_private_owner_data(self):
        item = make_item(self.owner, title="Casio fx-991")
        response = self.client.get(reverse("core:item_detail", args=[item.pk]))
        self.assertContains(response, "Casio fx-991")
        self.assertContains(response, self.owner.name)
        self.assertNotContains(response, self.owner.email)

    def test_inactive_owner_item_is_404_for_public(self):
        item = make_item(self.owner)
        self.owner.is_active = False
        self.owner.save()
        self.assertEqual(self.client.get(reverse("core:item_detail", args=[item.pk])).status_code, 404)

    def test_missing_item_404(self):
        self.assertEqual(self.client.get(reverse("core:item_detail", args=[987654])).status_code, 404)
