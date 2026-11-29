from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, TemplateView, UpdateView

from cart.models import Cart

from .forms import ProfileForm, SignUpForm

# Create your views here.
def logout_view(request):
    """Log out only on POST (the navbar button), so a link or image on another site can't log users out."""
    if request.method != "POST":
        return redirect("dashboard")  # typed in the address bar: go home instead of a 405 page
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect("login")


class SignUpView(SuccessMessageMixin, CreateView):
    form_class = SignUpForm
    template_name = "registration/signup.html"
    success_url = reverse_lazy("login")
    success_message = "Account created! You can now log in."

    @transaction.atomic
    def form_valid(self, form):
        response = super().form_valid(form)
        Cart.objects.get_or_create(user=self.object)
        return response

    def form_invalid(self, form):
        messages.error(self.request, "Please fix the errors below.")
        return super().form_invalid(form)


class ProfileView(LoginRequiredMixin, TemplateView):
    template_name = "accounts/profile.html"


class ProfileEditView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    form_class = ProfileForm
    template_name = "accounts/profile_form.html"
    success_url = reverse_lazy("profile")
    success_message = "Profile updated."

    def get_object(self, queryset=None):
        return self.request.user  # no id in the URL, so users can only ever edit themselves
