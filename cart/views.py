from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from accounts.models import CustomUser
from dashboard.views import RoleRequiredMixin

from .forms import CartEditForm, CatalogSearchForm, available_ebooks
from .models import Cart, CartItem, LibraryItem, Order, OrderItem


def cart_for(user, *, lock=False):
    # Repair missing carts for accounts created outside signup.
    queryset = Cart.objects.select_for_update() if lock else Cart.objects
    cart, _ = queryset.get_or_create(user=user)
    return cart


class ReaderCartView(RoleRequiredMixin, View):
    role = CustomUser.Role.READER


def catalog_ebooks():
    # Load authors, categories and files in 3 extra queries instead of 3 per book.
    return available_ebooks().prefetch_related("authors", "categories", "files")


class CatalogView(ReaderCartView):
    def get(self, request):
        form = CatalogSearchForm(request.GET)
        ebooks = catalog_ebooks()
        if form.is_valid():
            ebooks = form.filter(ebooks)
        return render(request, "cart/catalog.html", {"ebooks": ebooks, "form": form})


class EbookDetailView(ReaderCartView):
    def get(self, request, ebook_id):
        ebook = get_object_or_404(catalog_ebooks(), pk=ebook_id)  # hidden/inactive ebooks give 404
        in_cart = cart_for(request.user).items.filter(ebook=ebook).exists()
        owned = request.user.library.filter(ebook=ebook).exists()
        return render(request, "cart/detail.html", {"ebook": ebook, "in_cart": in_cart, "owned": owned})


def priced_lines(cart, user):
    """[(cart item, price or None, owned?)] and the total of what can be bought.
    Unavailable and already-owned ebooks get no price, so they are left out of the total."""
    items = list(cart.items.select_related("ebook").order_by("added_at", "pk"))
    ids = [item.ebook_id for item in items]
    prices = dict(available_ebooks().filter(pk__in=ids).values_list("pk", "price"))
    owned = set(user.library.filter(ebook_id__in=ids).values_list("ebook_id", flat=True))
    lines = [
        (item, None if item.ebook_id in owned else prices.get(item.ebook_id), item.ebook_id in owned)
        for item in items
    ]
    total = sum((price for _, price, _ in lines if price), Decimal("0.00"))
    return lines, total


class CartReviewView(ReaderCartView):
    def get(self, request):
        lines, total = priced_lines(cart_for(request.user), request.user)
        return render(request, "cart/review.html", {"lines": lines, "total": total})


class CheckoutView(ReaderCartView):
    """Demo checkout: turns the cart into a confirmed order and adds the ebooks to the library.
    No payment gateway is used and no money is collected."""

    @transaction.atomic
    def post(self, request):
        cart = cart_for(request.user, lock=True)  # lock: a double-click can't buy twice
        lines, total = priced_lines(cart, request.user)
        to_buy = [(item, price) for item, price, _ in lines if price]
        if not to_buy:
            messages.error(request, "Your cart has no ebooks you can buy.")
            return redirect("cart:review")
        if request.POST.get("total") != f"{total:.2f}":
            messages.error(request, "Prices or availability changed. Review your cart and place the order again.")
            return redirect("cart:review")

        order = Order.objects.create(user=request.user, total_amount=total, status=Order.Status.CONFIRMED)
        for item, price in to_buy:
            order_item = OrderItem.objects.create(order=order, ebook=item.ebook, unit_price=price)
            LibraryItem.objects.create(user=request.user, ebook=item.ebook, order_item=order_item)
        # bought and already-owned titles leave the cart; unavailable ones stay for the reader to review
        cart.items.filter(pk__in=[item.pk for item, price, owned in lines if price or owned]).delete()
        cart.save(update_fields=["updated_at"])
        messages.success(request, f"Order #{order.pk} confirmed. {len(to_buy)} ebook{'s' if len(to_buy) > 1 else ''} added to your library.")
        return redirect("cart:library")


class LibraryView(ReaderCartView):
    def get(self, request):
        items = (request.user.library.select_related("ebook")
                 .prefetch_related("ebook__authors", "ebook__files").order_by("-acquired_at"))
        return render(request, "cart/library.html", {"items": items})


class CartAddView(ReaderCartView):
    @transaction.atomic
    def post(self, request, ebook_id):
        cart = cart_for(request.user, lock=True)
        ebook = available_ebooks().filter(pk=ebook_id).first()
        if ebook is None:
            messages.error(request, "That ebook is unavailable.")
            return redirect("cart:catalog")
        if request.user.library.filter(ebook=ebook).exists():  # BR-06: no buying an owned ebook again
            messages.info(request, f"You already own {ebook.title}.")
            return redirect("cart:library")

        _, created = cart.items.get_or_create(ebook=ebook)
        if created:
            cart.save(update_fields=["updated_at"])
            messages.success(request, f"Added {ebook.title} to your cart.")
        else:
            messages.info(request, f"{ebook.title} is already in your cart.")
        return redirect("cart:review")


class CartEditView(ReaderCartView):
    def get(self, request):
        cart = cart_for(request.user)
        form = CartEditForm(initial={
            "ebooks": list(cart.items.values_list("ebook_id", flat=True)),
            "revision": cart.updated_at.isoformat(),
        })
        return render(request, "cart/edit.html", {"form": form})

    @transaction.atomic
    def post(self, request):
        cart = cart_for(request.user, lock=True)
        form = CartEditForm(request.POST)
        if not form.is_valid():
            return render(request, "cart/edit.html", {"form": form}, status=400)

        if form.cleaned_data["revision"] != cart.updated_at.isoformat():
            messages.error(request, "Your cart changed. Review it and save again.")
            return redirect("cart:edit")

        selected_ids = {ebook.pk for ebook in form.cleaned_data["ebooks"]}
        current_ids = set(cart.items.values_list("ebook_id", flat=True))
        if selected_ids != current_ids:
            cart.items.filter(ebook_id__in=current_ids - selected_ids).delete()
            CartItem.objects.bulk_create([
                CartItem(cart=cart, ebook_id=ebook_id)
                for ebook_id in selected_ids - current_ids
            ])
            cart.save(update_fields=["updated_at"])

        messages.success(request, "Cart updated.")
        return redirect("cart:review")


class CartRemoveView(ReaderCartView):
    @transaction.atomic
    def post(self, request, item_id):
        cart = cart_for(request.user, lock=True)
        item = get_object_or_404(cart.items.select_related("ebook"), pk=item_id)
        title = item.ebook.title
        item.delete()
        cart.save(update_fields=["updated_at"])
        messages.success(request, f"Removed {title} from your cart.")
        return redirect("cart:review")
