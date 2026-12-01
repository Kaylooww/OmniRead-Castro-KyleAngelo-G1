from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView

from accounts.models import CustomUser
from cart import storage
from cart.forms import available_ebooks
from cart.models import Ebook, EbookFile, LibraryItem, Order

from .forms import EbookForm, UserManageForm

# Create your views here.
Role = CustomUser.Role


@login_required
def dashboard(request):
    """Send each user to their own role's dashboard after login."""
    if request.user.role == Role.ADMIN:
        return redirect("admin_dashboard")
    return redirect("reader_dashboard")


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    role = None

    def test_func(self):
        return self.request.user.role == self.role  # wrong role -> 403 Forbidden


class ReaderDashboardView(RoleRequiredMixin, TemplateView):
    role = Role.READER
    template_name = "dashboard/reader.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        books = available_ebooks().prefetch_related("authors")  # only active, authorized, complete ebooks
        context["featured"] = books.filter(is_featured=True)[:6]
        context["new_arrivals"] = books.filter(is_featured=False).order_by("-created_at")[:6]
        return context


class AdminDashboardView(RoleRequiredMixin, TemplateView):
    role = Role.ADMIN
    template_name = "dashboard/admin.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reader_count"] = CustomUser.objects.filter(role=Role.READER).count()
        context["admin_count"] = CustomUser.objects.filter(role=Role.ADMIN).count()
        return context


# ===== Admin panel: manage users =====

class UserListView(RoleRequiredMixin, ListView):
    """Table of all users, with an optional search box (?q=...)."""
    role = Role.ADMIN
    template_name = "dashboard/user_list.html"
    context_object_name = "members"

    def get_queryset(self):
        users = CustomUser.objects.order_by("-date_joined")
        q = self.request.GET.get("q", "").strip()
        if q:
            users = users.filter(
                Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
            )
        return users


class UserEditView(RoleRequiredMixin, SuccessMessageMixin, UpdateView):
    """Change another user's role or deactivate them."""
    role = Role.ADMIN
    form_class = UserManageForm
    template_name = "dashboard/user_form.html"
    context_object_name = "member"
    success_url = reverse_lazy("user_list")
    success_message = "User updated."

    def get_queryset(self):
        # Admins cannot edit themselves here, so they can't remove their own admin access by mistake
        return CustomUser.objects.exclude(pk=self.request.user.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["library"] = self.object.library.select_related("ebook").order_by("-acquired_at")
        return context


class UserDeleteView(RoleRequiredMixin, DeleteView):
    """GET shows a confirmation page; POST deletes the account and everything that belongs to it."""
    role = Role.ADMIN
    template_name = "dashboard/user_confirm_delete.html"
    context_object_name = "member"
    success_url = reverse_lazy("user_list")

    def get_queryset(self):
        return CustomUser.objects.exclude(pk=self.request.user.pk)  # an admin can't delete their own account

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["order_count"] = self.object.orders.count()
        context["library_count"] = self.object.library.count()
        return context

    def form_valid(self, form):
        member = self.object
        with transaction.atomic():
            # Purchase records are PROTECTed, so remove them on purpose before the account.
            LibraryItem.objects.filter(user=member).delete()
            Order.objects.filter(user=member).delete()  # order items go with their order
            member.delete()  # the cart is removed automatically (CASCADE)
        messages.success(self.request, f"Deleted the account {member.email}.")
        return redirect(self.success_url)


class RevokePurchaseView(RoleRequiredMixin, View):
    """Remove an ebook from a reader's library. The order stays as a record;
    the reader has to buy the ebook again to get it back."""
    role = Role.ADMIN

    def post(self, request, pk, item_id):
        item = get_object_or_404(LibraryItem.objects.select_related("ebook", "user"), pk=item_id, user_id=pk)
        item.delete()
        messages.success(request, f"Revoked {item.ebook.title} from {item.user.email}. "
                                  "They must buy it again to get it back.")
        return redirect("user_edit", pk=pk)


# ===== Admin panel: manage ebooks =====

class EbookListView(RoleRequiredMixin, ListView):
    """Every ebook (active or hidden), with an optional title/author search (?q=...)."""
    role = Role.ADMIN
    template_name = "dashboard/ebook_list.html"
    context_object_name = "ebooks"

    def get_queryset(self):
        ebooks = Ebook.objects.prefetch_related("authors", "categories", "files").order_by("-created_at")
        q = self.request.GET.get("q", "").strip()
        if q:
            ebooks = ebooks.filter(Q(title__icontains=q) | Q(authors__author_name__icontains=q)).distinct()
        return ebooks


class EbookSaveMixin(RoleRequiredMixin):
    """Shared by add and edit: save the ebook, its names and its files in one transaction."""
    role = Role.ADMIN
    model = Ebook
    form_class = EbookForm
    template_name = "dashboard/ebook_form.html"
    success_url = reverse_lazy("ebook_list")

    def form_valid(self, form):
        try:
            with transaction.atomic():  # an upload error undoes the whole save
                ebook = form.save()
                form.save_names(ebook)
                for fmt, upload in form.new_files():
                    path = f"{ebook.pk}/{fmt.lower()}.{fmt.lower()}"
                    storage.upload(path, upload.read(), upload.content_type or "application/octet-stream")
                    EbookFile.objects.update_or_create(ebook=ebook, file_format=fmt, defaults={"storage_path": path})
        except storage.StorageError as exc:
            messages.error(self.request, f"{exc} Nothing was saved.")
            return self.render_to_response(self.get_context_data(form=form))
        messages.success(self.request, f"Saved {ebook.title}.")
        return redirect(self.success_url)

    def form_invalid(self, form):
        messages.error(self.request, "Please fix the errors below.")
        return super().form_invalid(form)


class EbookCreateView(EbookSaveMixin, CreateView):
    pass


class EbookUpdateView(EbookSaveMixin, UpdateView):
    pass  # UpdateView returns 404 for an ebook id that does not exist
