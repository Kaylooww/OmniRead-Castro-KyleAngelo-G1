from decimal import Decimal

from django import forms
from django.conf import settings

from accounts.models import CustomUser
from cart.models import Author, Category, Ebook, EbookFile


class UserManageForm(forms.ModelForm):
    """What an admin may change about another user: their role and whether they can log in."""

    class Meta:
        model = CustomUser
        fields = ("role", "is_active")
        labels = {"is_active": "Account is active (can log in)"}


def split_names(text):
    """'Ana Reyes, Jose Cruz' -> ['Ana Reyes', 'Jose Cruz'] (no blanks, no repeats)."""
    names = []
    for name in text.split(","):
        name = " ".join(name.split())
        if name and name.lower() not in [n.lower() for n in names]:
            names.append(name)
    return names


# First bytes of each format, so a renamed .exe or image can't pass as an ebook.
FILE_RULES = {
    EbookFile.Format.PDF: (".pdf", lambda head: head.startswith(b"%PDF-")),
    EbookFile.Format.EPUB: (".epub", lambda head: head.startswith(b"PK") and b"application/epub+zip" in head),
}


class EbookForm(forms.ModelForm):
    """Add or edit an ebook. Authors, categories and genres are typed as comma-separated names."""
    price = forms.DecimalField(min_value=Decimal("0.01"), max_digits=10, decimal_places=2, label="Price (PHP)")
    author_names = forms.CharField(max_length=500, label="Authors", help_text="Separate names with commas.")
    category_names = forms.CharField(max_length=500, required=False, label="Categories",
                                     help_text="e.g. Fiction, Education. Separate with commas.")
    genre_names = forms.CharField(max_length=500, required=False, label="Genres",
                                  help_text="e.g. Mystery, Romance. Separate with commas.")
    pdf_file = forms.FileField(required=False, label="PDF file")
    epub_file = forms.FileField(required=False, label="EPUB file")

    field_order = ("title", "author_names", "synopsis", "price", "cover_url", "category_names",
                   "genre_names", "pdf_file", "epub_file")  # checkboxes follow at the end

    class Meta:
        model = Ebook
        fields = ("title", "synopsis", "price", "cover_url",
                  "distribution_authorized", "is_active", "is_featured")
        labels = {
            "cover_url": "Cover image URL",
            "distribution_authorized": "I am authorized to distribute this ebook DRM-free",
            "is_active": "Show in the store (active)",
            "is_featured": "Featured",
        }
        widgets = {"synopsis": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:  # editing: show the current names in the text boxes
            self.initial["author_names"] = ", ".join(a.author_name for a in self.instance.authors.all())
            for kind, field in ((Category.Type.CATEGORY, "category_names"), (Category.Type.GENRE, "genre_names")):
                self.initial[field] = ", ".join(
                    c.category_name for c in self.instance.categories.all() if c.category_type == kind
                )
        current = self.current_formats()
        for fmt, field in ((EbookFile.Format.PDF, "pdf_file"), (EbookFile.Format.EPUB, "epub_file")):
            if fmt in current:
                self.fields[field].help_text = "A file is already uploaded. Choose a new one only to replace it."

    def current_formats(self):
        if not self.instance.pk:
            return set()
        return set(self.instance.files.exclude(storage_path="").values_list("file_format", flat=True))

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if not title:
            raise forms.ValidationError("Enter a title.")
        return title

    def clean_author_names(self):
        names = split_names(self.cleaned_data["author_names"])
        if not names:
            raise forms.ValidationError("Enter at least one author.")
        if any(len(n) > 150 for n in names):
            raise forms.ValidationError("Each author name must be 150 characters or fewer.")
        return names

    def clean_category_names(self):
        return self._clean_category_list("category_names")

    def clean_genre_names(self):
        return self._clean_category_list("genre_names")

    def _clean_category_list(self, field):
        names = split_names(self.cleaned_data[field])
        if any(len(n) > 100 for n in names):
            raise forms.ValidationError("Each name must be 100 characters or fewer.")
        return names

    def _clean_file(self, field, fmt):
        upload = self.cleaned_data.get(field)
        if not upload:
            return None
        extension, looks_right = FILE_RULES[fmt]
        if not upload.name.lower().endswith(extension):
            raise forms.ValidationError(f"Upload a {extension} file.")
        if upload.size > settings.MAX_EBOOK_FILE_MB * 1024 * 1024:
            raise forms.ValidationError(f"The file must be {settings.MAX_EBOOK_FILE_MB} MB or smaller.")
        head = upload.read(64)
        upload.seek(0)
        if not looks_right(head):
            raise forms.ValidationError(f"This is not a valid {fmt} file.")
        return upload

    def clean_pdf_file(self):
        return self._clean_file("pdf_file", EbookFile.Format.PDF)

    def clean_epub_file(self):
        return self._clean_file("epub_file", EbookFile.Format.EPUB)

    def clean(self):
        data = super().clean()
        # BR-04: an ebook shown in the store needs authorization, a category or genre, and a file.
        if data.get("is_active"):
            if not data.get("distribution_authorized"):
                self.add_error("distribution_authorized", "Only authorized ebooks can be shown in the store.")
            if not (data.get("category_names") or data.get("genre_names")):
                self.add_error("category_names", "Add at least one category or genre before showing it in the store.")
            has_file = data.get("pdf_file") or data.get("epub_file") or self.current_formats()
            if not has_file:
                self.add_error("pdf_file", "Upload a PDF or EPUB file before showing it in the store.")
        return data

    def new_files(self):
        """[(format, uploaded file), ...] for the files chosen in this submit."""
        pairs = ((EbookFile.Format.PDF, "pdf_file"), (EbookFile.Format.EPUB, "epub_file"))
        return [(fmt, self.cleaned_data[field]) for fmt, field in pairs if self.cleaned_data.get(field)]

    def save_names(self, ebook):
        """Link the ebook to its authors and categories, creating any new names."""
        ebook.authors.set([
            Author.objects.filter(author_name__iexact=name).first() or Author.objects.create(author_name=name)
            for name in self.cleaned_data["author_names"]
        ])
        categories = []
        for kind, field in ((Category.Type.CATEGORY, "category_names"), (Category.Type.GENRE, "genre_names")):
            for name in self.cleaned_data[field]:
                category = Category.objects.filter(category_name__iexact=name, category_type=kind).first()
                categories.append(category or Category.objects.create(category_name=name, category_type=kind))
        ebook.categories.set(categories)
