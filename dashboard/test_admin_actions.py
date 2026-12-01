"""Featured books on the reader dashboard, and the admin's delete-account and revoke-purchase actions."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from cart.models import Author, Cart, Category, Ebook, EbookFile, LibraryItem, Order

User = get_user_model()


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class AdminActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(username="admin", email="admin@example.com", role=User.Role.ADMIN)
        cls.reader = User.objects.create_user(username="reader", email="reader@example.com")
        author = Author.objects.create(author_name="Ana Reyes")
        category = Category.objects.create(category_name="Fiction", category_type=Category.Type.CATEGORY)
        cls.featured = cls.make_ebook("Featured Book", author, category, is_featured=True)
        cls.plain = cls.make_ebook("Plain Book", author, category)
        cls.hidden = cls.make_ebook("Hidden Featured", author, category, is_featured=True, is_active=False)

    @staticmethod
    def make_ebook(title, author, category, **flags):
        values = {"is_active": True, "distribution_authorized": True, **flags}
        ebook = Ebook.objects.create(title=title, price="149.00", **values)
        ebook.authors.add(author)
        ebook.categories.add(category)
        EbookFile.objects.create(ebook=ebook, file_format="PDF", storage_path="x.pdf")
        return ebook

    def buy(self, ebook):
        """Give the reader the ebook through a real demo checkout."""
        Cart.objects.get_or_create(user=self.reader)[0].items.create(ebook=ebook)
        self.client.force_login(self.reader)
        self.client.post(reverse("cart:checkout"), {"total": "149.00"})
        return LibraryItem.objects.get(user=self.reader, ebook=ebook)

    # ----- reader dashboard -----

    def test_dashboard_shows_featured_and_new_arrivals(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("reader_dashboard"))
        self.assertEqual(list(response.context["featured"]), [self.featured])
        self.assertEqual(list(response.context["new_arrivals"]), [self.plain])
        self.assertContains(response, "Featured Book")
        self.assertNotContains(response, "Hidden Featured")  # inactive ebooks stay hidden

    # ----- revoke purchase -----

    def test_admin_revokes_purchase_and_reader_can_buy_again(self):
        item = self.buy(self.featured)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("revoke_purchase", args=[self.reader.pk, item.pk]), follow=True)
        self.assertContains(response, "Revoked Featured Book from reader@example.com.")
        self.assertFalse(LibraryItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(Order.objects.filter(user=self.reader).exists())  # the purchase record stays

        self.client.force_login(self.reader)
        self.client.post(reverse("cart:add", args=[self.featured.pk]))
        self.assertTrue(Cart.objects.get(user=self.reader).items.filter(ebook=self.featured).exists())

    def test_revoke_checks_owner_and_method(self):
        item = self.buy(self.featured)
        self.client.force_login(self.admin)
        wrong_user = reverse("revoke_purchase", args=[self.admin.pk, item.pk])
        self.assertEqual(self.client.post(wrong_user).status_code, 404)
        self.assertEqual(self.client.get(reverse("revoke_purchase", args=[self.reader.pk, item.pk])).status_code, 405)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(reverse("revoke_purchase", args=[self.reader.pk, item.pk])).status_code, 403)
        self.assertTrue(LibraryItem.objects.filter(pk=item.pk).exists())

    # ----- delete account -----

    def test_admin_deletes_reader_with_purchases(self):
        self.buy(self.featured)
        self.client.force_login(self.admin)
        url = reverse("user_delete", args=[self.reader.pk])
        confirm = self.client.get(url)
        self.assertContains(confirm, "1 order")
        self.assertTrue(User.objects.filter(pk=self.reader.pk).exists())  # GET only asks

        response = self.client.post(url, follow=True)
        self.assertContains(response, "Deleted the account reader@example.com.")
        self.assertFalse(User.objects.filter(pk=self.reader.pk).exists())
        self.assertFalse(Order.objects.exists())
        self.assertFalse(LibraryItem.objects.exists())
        self.assertTrue(Ebook.objects.filter(pk=self.featured.pk).exists())  # the ebook itself stays

    def test_delete_is_admin_only_and_not_self(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(reverse("user_delete", args=[self.admin.pk])).status_code, 404)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(reverse("user_delete", args=[self.admin.pk])).status_code, 403)
        self.assertEqual(User.objects.count(), 2)
