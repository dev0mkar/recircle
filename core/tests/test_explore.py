from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import Category, Item

from .helpers import RcTestCase, make_category, make_item, make_user

URL = reverse("core:explore")


class ExploreTests(RcTestCase):
    def setUp(self):
        super().setUp()
        self.asha = make_user("asha", name="Asha Rao")
        self.ravi = make_user("ravi", name="Ravi Kumar")
        self.books = make_category("Books")
        self.calcs = make_category("Calculators")
        self.maths = make_item(self.asha, title="Engineering Maths", category=self.books,
                               description="Kreyszig textbook", sharing_type="donate", condition="good")
        self.casio = make_item(self.ravi, title="Casio fx-991ES", category=self.calcs,
                               description="Scientific calculator", sharing_type="lend", condition="new")
        self.bag = make_item(self.ravi, title="Laptop bag", category=make_category("Bags"),
                             description="Black backpack", sharing_type="exchange", condition="used")

    def titles(self, response):
        return [item.title for item in response.context["page_obj"].object_list]

    def test_public_and_lists_available_items(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.titles(response)), 3)
        self.assertContains(response, "Shared by Asha Rao")
        self.assertNotContains(response, self.asha.email)

    def test_hides_unavailable_archived_and_inactive_owner_items(self):
        make_item(self.asha, title="Reserved thing", status=Item.Status.RESERVED)
        make_item(self.asha, title="Lent thing", status=Item.Status.LENT)
        make_item(self.asha, title="Given thing", status=Item.Status.GIVEN)
        make_item(self.asha, title="Archived thing", is_archived=True)
        ghost = make_user("ghost", is_active=False)
        make_item(ghost, title="Ghost thing")
        titles = self.titles(self.client.get(URL))
        for hidden in ("Reserved thing", "Lent thing", "Given thing", "Archived thing", "Ghost thing"):
            self.assertNotIn(hidden, titles)

    def test_keyword_search_title_and_description_case_insensitive(self):
        self.assertEqual(self.titles(self.client.get(URL, {"q": "casio"})), ["Casio fx-991ES"])
        self.assertEqual(self.titles(self.client.get(URL, {"q": "KREYSZIG"})), ["Engineering Maths"])

    def test_multi_word_search_requires_all_words(self):
        self.assertEqual(self.titles(self.client.get(URL, {"q": "black backpack"})), ["Laptop bag"])
        self.assertEqual(self.titles(self.client.get(URL, {"q": "black calculator"})), [])

    def test_filters(self):
        self.assertEqual(self.titles(self.client.get(URL, {"category": self.calcs.pk})), ["Casio fx-991ES"])
        self.assertEqual(self.titles(self.client.get(URL, {"sharing_type": "exchange"})), ["Laptop bag"])
        self.assertEqual(self.titles(self.client.get(URL, {"condition": "good"})), ["Engineering Maths"])
        combined = self.client.get(URL, {"sharing_type": "lend", "condition": "new", "q": "fx"})
        self.assertEqual(self.titles(combined), ["Casio fx-991ES"])

    def test_invalid_filter_values_are_ignored(self):
        response = self.client.get(URL, {"sharing_type": "sell", "category": "abc", "sort": "random"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.titles(response)), 3)

    def test_sorting(self):
        Item.objects.filter(pk=self.maths.pk).update(created_at="2026-01-01T10:00:00Z")
        newest = self.titles(self.client.get(URL))
        oldest = self.titles(self.client.get(URL, {"sort": "oldest"}))
        self.assertEqual(newest[-1], "Engineering Maths")
        self.assertEqual(oldest[0], "Engineering Maths")

    def test_pagination_keeps_filters(self):
        for number in range(14):
            make_item(self.asha, title=f"Notebook {number}", category=self.books, sharing_type="donate")
        response = self.client.get(URL, {"category": self.books.pk})
        self.assertEqual(len(self.titles(response)), 12)
        self.assertContains(response, f"category={self.books.pk}&amp;page=2")
        page_two = self.client.get(URL, {"category": self.books.pk, "page": 2})
        self.assertEqual(len(self.titles(page_two)), 3)

    def test_empty_search_state_and_clear_link(self):
        response = self.client.get(URL, {"q": "nonexistent-xyz"})
        self.assertContains(response, "No items match your search")
        self.assertContains(response, "Clear filters")

    def test_inactive_category_not_offered_as_filter(self):
        Category.objects.filter(pk=self.calcs.pk).update(is_active=False)
        response = self.client.get(URL)
        self.assertNotContains(response, f'<option value="{self.calcs.pk}">')

    def test_query_count_does_not_grow_with_items(self):
        for number in range(8):
            make_item(self.asha, title=f"Extra {number}")
        with CaptureQueriesContext(connection) as queries:
            self.client.get(URL)
        # session-less guest: count + page + categories (+ small overhead), not one per card
        self.assertLess(len(queries), 8)

    def test_search_input_is_escaped(self):
        response = self.client.get(URL, {"q": "<script>alert(1)</script>"})
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")


class NavigationLinkTests(RcTestCase):
    def test_no_placeholder_links_remain_on_public_pages(self):
        for name in ("core:home", "core:explore"):
            response = self.client.get(reverse(name))
            self.assertNotContains(response, 'data-placeholder')
            self.assertNotContains(response, 'href="#"')
            self.assertContains(response, f'href="{URL}"')
