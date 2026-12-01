from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from cart.forms import available_ebooks
from cart.models import Ebook, EbookFile
from cart.storage import StorageError

User = get_user_model()
PDF = b"%PDF-1.4 demo ebook"
EPUB = b"PK\x03\x04" + b"\x00" * 26 + b"mimetypeapplication/epub+zip"


def pdf_upload(content=PDF, name="book.pdf"):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
@mock.patch("cart.storage.upload")  # never call the real Supabase bucket from tests
class AdminEbookTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(username="admin", email="admin@example.com", role=User.Role.ADMIN)
        cls.reader = User.objects.create_user(username="reader", email="reader@example.com")

    def setUp(self):
        self.client.force_login(self.admin)

    def form_data(self, **changes):
        data = {
            "title": "The Quiet Library", "synopsis": "A demo.", "price": "149.00", "cover_url": "",
            "author_names": "Ana Reyes, Jose Cruz", "category_names": "Fiction", "genre_names": "Mystery",
            "distribution_authorized": "on", "is_active": "on",
        }
        data.update(changes)
        return {k: v for k, v in data.items() if v is not None}

    def test_admin_adds_ebook_with_pdf(self, upload):
        response = self.client.post(reverse("ebook_add"), self.form_data(pdf_file=pdf_upload()), follow=True)
        self.assertRedirects(response, reverse("ebook_list"))
        self.assertContains(response, "Saved The Quiet Library.")
        ebook = Ebook.objects.get(title="The Quiet Library")
        self.assertEqual(sorted(a.author_name for a in ebook.authors.all()), ["Ana Reyes", "Jose Cruz"])
        self.assertEqual(ebook.categories.count(), 2)
        self.assertEqual(ebook.files.get().storage_path, f"{ebook.pk}/pdf.pdf")
        upload.assert_called_once_with(f"{ebook.pk}/pdf.pdf", PDF, "application/pdf")
        self.assertIn(ebook, available_ebooks())  # readers can now find it

    def test_admin_adds_epub(self, upload):
        epub = SimpleUploadedFile("book.epub", EPUB, content_type="application/epub+zip")
        self.client.post(reverse("ebook_add"), self.form_data(epub_file=epub))
        self.assertEqual(EbookFile.objects.get().file_format, "EPUB")

    def test_active_ebook_without_file_is_rejected(self, upload):
        response = self.client.post(reverse("ebook_add"), self.form_data())
        self.assertContains(response, "Upload a PDF or EPUB file before showing it in the store.")
        self.assertFalse(Ebook.objects.exists())
        upload.assert_not_called()

    def test_hidden_draft_can_be_saved_without_file(self, upload):
        self.client.post(reverse("ebook_add"), self.form_data(is_active=None, genre_names="", category_names=""))
        self.assertFalse(Ebook.objects.get().is_active)

    def test_invalid_input_is_rejected(self, upload):
        fake_pdf = pdf_upload(content=b"MZ not really a pdf")
        response = self.client.post(reverse("ebook_add"), self.form_data(
            price="-5", author_names=" , ", pdf_file=fake_pdf,
        ))
        for message in ("Ensure this value is greater than or equal to 0.01.",
                        "Enter at least one author.", "This is not a valid PDF file."):
            self.assertContains(response, message)
        self.assertFalse(Ebook.objects.exists())

    def test_storage_failure_saves_nothing(self, upload):
        upload.side_effect = StorageError("The file could not be uploaded to storage. Please try again.")
        response = self.client.post(reverse("ebook_add"), self.form_data(pdf_file=pdf_upload()))
        self.assertContains(response, "Nothing was saved.")
        self.assertFalse(Ebook.objects.exists())
        self.assertFalse(EbookFile.objects.exists())

    def test_edit_keeps_existing_file(self, upload):
        self.client.post(reverse("ebook_add"), self.form_data(pdf_file=pdf_upload()))
        ebook = Ebook.objects.get()
        edit_url = reverse("ebook_edit", args=[ebook.pk])
        self.assertContains(self.client.get(edit_url), "Ana Reyes, Jose Cruz")
        self.client.post(edit_url, self.form_data(price="99.50", author_names="Ana Reyes"))
        ebook.refresh_from_db()
        self.assertEqual(ebook.price, Decimal("99.50"))
        self.assertEqual(ebook.authors.count(), 1)
        self.assertEqual(ebook.files.count(), 1)  # no new upload needed to stay active
        self.assertEqual(upload.call_count, 1)

    def test_readers_and_guests_are_blocked(self, upload):
        urls = [reverse("ebook_list"), reverse("ebook_add")]
        self.client.force_login(self.reader)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(reverse("ebook_add"), self.form_data()).status_code, 403)
        self.client.logout()
        for url in urls:
            self.assertRedirects(self.client.get(url), f'{reverse("login")}?next={url}')
        self.assertFalse(Ebook.objects.exists())

    def test_edit_unknown_ebook_is_404(self, upload):
        self.assertEqual(self.client.get(reverse("ebook_edit", args=[99999])).status_code, 404)
