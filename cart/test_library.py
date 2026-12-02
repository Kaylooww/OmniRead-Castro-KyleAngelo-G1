"""Tests for demo checkout (orders) and the personal library (F-07)."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Author, Cart, Category, Ebook, EbookFile, LibraryItem, Order

User = get_user_model()


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class CheckoutAndLibraryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = User.objects.create_user(username="reader", email="reader@example.com")
        cls.other = User.objects.create_user(username="other", email="other@example.com")
        cls.admin = User.objects.create_user(username="admin", email="admin@example.com", role=User.Role.ADMIN)
        author = Author.objects.create(author_name="Ana Reyes")
        category = Category.objects.create(category_name="Fiction", category_type=Category.Type.CATEGORY)
        cls.books = []
        for title, price in (("First Ebook", "149.00"), ("Second Ebook", "199.00")):
            ebook = Ebook.objects.create(title=title, price=price, is_active=True, distribution_authorized=True)
            ebook.authors.add(author)
            ebook.categories.add(category)
            EbookFile.objects.create(ebook=ebook, file_format="PDF", storage_path=f"{title}.pdf")
            cls.books.append(ebook)

    def setUp(self):
        self.client.force_login(self.reader)

    def fill_cart(self, *ebooks):
        cart, _ = Cart.objects.get_or_create(user=self.reader)
        for ebook in ebooks:
            cart.items.create(ebook=ebook)
        return cart

    def checkout(self, total, **kwargs):
        return self.client.post(reverse("cart:checkout"), {"total": total}, **kwargs)

    def test_checkout_creates_order_and_library(self):
        cart = self.fill_cart(*self.books)
        response = self.checkout("348.00", follow=True)
        self.assertRedirects(response, reverse("cart:library"))
        order = Order.objects.get(user=self.reader)
        self.assertContains(response, f"Order #{order.pk} confirmed. 2 ebooks added to your library.")
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(order.total_amount, Decimal("348.00"))
        self.assertEqual(sum(i.unit_price for i in order.items.all()), order.total_amount)  # BR-07
        self.assertEqual(LibraryItem.objects.filter(user=self.reader).count(), 2)
        self.assertFalse(cart.items.exists())
        self.assertContains(response, "First Ebook")

    def test_empty_cart_cannot_check_out(self):
        response = self.checkout("0.00", follow=True)
        self.assertContains(response, "Your cart has no ebooks you can buy.")
        self.assertFalse(Order.objects.exists())

    def test_changed_price_stops_checkout(self):
        self.fill_cart(self.books[0])
        self.books[0].price = Decimal("999.00")
        self.books[0].save(update_fields=["price"])
        response = self.checkout("149.00", follow=True)  # the total the reader saw before the change
        self.assertContains(response, "Prices or availability changed.")
        self.assertFalse(Order.objects.exists())

    def test_owned_ebook_cannot_be_bought_again(self):
        self.fill_cart(self.books[0])
        self.checkout("149.00")
        response = self.client.post(reverse("cart:add", args=[self.books[0].pk]), follow=True)
        self.assertContains(response, "You already own First Ebook.")
        self.assertFalse(Cart.objects.get(user=self.reader).items.exists())
        detail = self.client.get(reverse("cart:detail", args=[self.books[0].pk]))
        self.assertContains(detail, "You own this ebook.")

    def test_checkout_requires_login_and_post(self):
        self.assertEqual(self.client.get(reverse("cart:checkout")).status_code, 405)
        self.client.logout()
        checkout_url, library_url = reverse("cart:checkout"), reverse("cart:library")
        self.assertRedirects(self.client.post(checkout_url), f'{reverse("login")}?next={checkout_url}')
        self.assertRedirects(self.client.get(library_url), f'{reverse("login")}?next={library_url}')
        self.assertFalse(Order.objects.exists())

    def test_library_shows_only_my_ebooks(self):
        self.fill_cart(self.books[0])
        self.checkout("149.00")
        self.client.force_login(self.other)
        response = self.client.get(reverse("cart:library"))
        self.assertContains(response, "Your library is empty")
        self.assertNotContains(response, "First Ebook")

    def test_admin_cannot_open_library_or_checkout(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("cart:library")).status_code, 403)
        self.assertEqual(self.checkout("149.00").status_code, 403)

    def test_purchased_ebook_cannot_be_deleted(self):
        from django.db.models import ProtectedError
        self.fill_cart(self.books[0])
        self.checkout("149.00")
        with self.assertRaises(ProtectedError):  # BR-13
            self.books[0].delete()
