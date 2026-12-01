from django import forms
from django.db.models import Exists, OuterRef, Q

from .models import Category, Ebook, EbookFile


def available_ebooks():
    return Ebook.objects.filter(
        Exists(Ebook.authors.through.objects.filter(ebook_id=OuterRef("pk"))),
        Exists(Ebook.categories.through.objects.filter(ebook_id=OuterRef("pk"))),
        Exists(
            EbookFile.objects.filter(ebook_id=OuterRef("pk")).exclude(storage_path="")
        ),
        is_active=True,
        distribution_authorized=True,
    ).exclude(title="").order_by("title", "pk")


class CatalogSearchForm(forms.Form):
    """Search box + category/genre filter for Explore Books (sent with GET)."""
    q = forms.CharField(required=False, max_length=100, label="Search")
    category = forms.ModelChoiceField(
        queryset=Category.objects.order_by("category_type", "category_name"),
        required=False,
        empty_label="All categories and genres",
        error_messages={"invalid_choice": "That category or genre does not exist."},
    )

    def filter(self, ebooks):
        """Narrow the ebooks to the search words and chosen category."""
        q = self.cleaned_data["q"].strip()
        if q:
            ebooks = ebooks.filter(
                Q(title__icontains=q)
                | Q(authors__author_name__icontains=q)
                | Q(categories__category_name__icontains=q)
            ).distinct()  # one ebook can match through several authors/categories
        if self.cleaned_data["category"]:
            ebooks = ebooks.filter(categories=self.cleaned_data["category"])
        return ebooks


class EbookChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, ebook):
        return f"{ebook.title} (PHP {ebook.price:,.2f})"


class CartEditForm(forms.Form):
    ebooks = EbookChoiceField(
        queryset=Ebook.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Ebooks in your cart",
        error_messages={
            "invalid_choice": "One of your selected ebooks is unavailable.",
            "invalid_pk_value": "One of your selected ebook IDs is invalid.",
        },
    )
    revision = forms.CharField(widget=forms.HiddenInput, max_length=40)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ebooks"].queryset = available_ebooks()
