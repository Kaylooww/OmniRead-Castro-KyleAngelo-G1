"""The reader dashboard shows featured ebooks and new arrivals from the catalog."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from cart.models import Author, Category, Ebook, EbookFile

User = get_user_model()


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class ReaderDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = User.objects.create_user(username="reader", email="reader@example.com")
        author = Author.objects.create(author_name="Ana Reyes")
        category = Category.objects.create(category_name="Fiction", category_type=Category.Type.CATEGORY)
        books = {}
        for title, flags in (("Featured Book", {"is_featured": True}), ("Plain Book", {}),
                             ("Hidden Featured", {"is_featured": True, "is_active": False})):
            values = {"is_active": True, "distribution_authorized": True, **flags}
            ebook = Ebook.objects.create(title=title, price="149.00", **values)
            ebook.authors.add(author)
            ebook.categories.add(category)
            EbookFile.objects.create(ebook=ebook, file_format="PDF", storage_path="x.pdf")
            books[title] = ebook
        cls.books = books

    def test_dashboard_shows_featured_and_new_arrivals(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("reader_dashboard"))
        self.assertEqual(list(response.context["featured"]), [self.books["Featured Book"]])
        self.assertEqual(list(response.context["new_arrivals"]), [self.books["Plain Book"]])
        self.assertContains(response, "Featured Book")
        self.assertNotContains(response, "Hidden Featured")  # inactive ebooks stay hidden

    def test_dashboard_empty_state_without_featured_books(self):
        Ebook.objects.update(is_featured=False)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(reverse("reader_dashboard")), "No featured books yet")
