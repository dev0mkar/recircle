from io import StringIO

from django.core.management import call_command
from django.urls import reverse

from core.constants import DEFAULT_CATEGORIES
from core.models import Category

from .helpers import RcTestCase, make_category, make_item, make_user


class DefaultCategoryTests(RcTestCase):
    def test_migration_seeded_default_categories(self):
        names = set(Category.objects.values_list("name", flat=True))
        self.assertTrue({name for name, _ in DEFAULT_CATEGORIES} <= names)

    def test_seed_command_is_idempotent(self):
        before = Category.objects.count()
        call_command("seed_categories", stdout=StringIO())
        call_command("seed_categories", stdout=StringIO())
        self.assertEqual(Category.objects.count(), before)

    def test_seed_command_recreates_missing_category(self):
        Category.objects.filter(name="Bags").delete()
        out = StringIO()
        call_command("seed_categories", stdout=out)
        self.assertTrue(Category.objects.filter(name="Bags").exists())
        self.assertIn("1 category created", out.getvalue())


class CategoryAccessTests(RcTestCase):
    def test_guest_redirected_to_login(self):
        response = self.client.get(reverse("core:admin_categories"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("core:login"), response.url)

    def test_student_gets_403_everywhere(self):
        self.login(make_user("stu"))
        category = make_category()
        self.assertEqual(self.client.get(reverse("core:admin_categories")).status_code, 403)
        self.assertEqual(self.client.get(reverse("core:admin_category_create")).status_code, 403)
        self.assertEqual(self.client.post(reverse("core:admin_category_create"), {"name": "Hack"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("core:admin_category_toggle", args=[category.pk])).status_code, 403)
        self.assertFalse(Category.objects.filter(name="Hack").exists())
        category.refresh_from_db()
        self.assertTrue(category.is_active)


class CategoryManagementTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.login(make_user("boss", is_admin=True))

    def test_list_and_search(self):
        response = self.client.get(reverse("core:admin_categories"), {"q": "calc"})
        self.assertContains(response, "Calculators")
        self.assertNotContains(response, "Stationery")

    def test_filter_inactive(self):
        Category.objects.filter(name="Bags").update(is_active=False)
        response = self.client.get(reverse("core:admin_categories"), {"status": "inactive"})
        self.assertContains(response, "Bags")
        self.assertNotContains(response, "Calculators")

    def test_create_category_normalises_name(self):
        response = self.client.post(reverse("core:admin_category_create"), {
            "name": "  Lab   Coats ", "description": "Aprons and lab coats", "is_active": "on",
        })
        self.assertRedirects(response, reverse("core:admin_categories"))
        self.assertTrue(Category.objects.filter(name="Lab Coats", is_active=True).exists())

    def test_duplicate_name_rejected_case_insensitive(self):
        response = self.client.post(reverse("core:admin_category_create"), {"name": "books"})
        self.assertContains(response, "already exists")
        self.assertEqual(Category.objects.filter(name__iexact="books").count(), 1)

    def test_edit_category_and_keep_own_name(self):
        category = Category.objects.get(name="Bags")
        response = self.client.post(reverse("core:admin_category_edit", args=[category.pk]), {
            "name": "Bags", "description": "Updated", "is_active": "on",
        })
        self.assertRedirects(response, reverse("core:admin_categories"))
        category.refresh_from_db()
        self.assertEqual(category.description, "Updated")

    def test_edit_to_existing_name_rejected(self):
        category = Category.objects.get(name="Bags")
        response = self.client.post(reverse("core:admin_category_edit", args=[category.pk]), {"name": "BOOKS"})
        self.assertContains(response, "already exists")

    def test_toggle_requires_post_and_keeps_items(self):
        category = make_category("Bags")
        item = make_item(make_user("owner"), category=category)
        self.assertEqual(self.client.get(reverse("core:admin_category_toggle", args=[category.pk])).status_code, 405)
        self.client.post(reverse("core:admin_category_toggle", args=[category.pk]))
        category.refresh_from_db()
        item.refresh_from_db()
        self.assertFalse(category.is_active)
        self.assertEqual(item.category_id, category.pk)
        self.client.post(reverse("core:admin_category_toggle", args=[category.pk]))
        category.refresh_from_db()
        self.assertTrue(category.is_active)

    def test_missing_category_is_404(self):
        self.assertEqual(self.client.get(reverse("core:admin_category_edit", args=[99999])).status_code, 404)
