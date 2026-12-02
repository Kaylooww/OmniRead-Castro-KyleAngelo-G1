from django.urls import path

from .views import (
    AdminDashboardView, EbookCreateView, EbookListView, EbookUpdateView, ReaderDashboardView,
    RevokePurchaseView, UserDeleteView, UserEditView, UserListView, dashboard,
)

urlpatterns = [
    path("dashboard/admin/ebooks/", EbookListView.as_view(), name="ebook_list"),
    path("dashboard/admin/ebooks/new/", EbookCreateView.as_view(), name="ebook_add"),
    path("dashboard/admin/ebooks/<int:pk>/edit/", EbookUpdateView.as_view(), name="ebook_edit"),
    path("", dashboard, name="dashboard"),
    path("dashboard/reader/", ReaderDashboardView.as_view(), name="reader_dashboard"),
    path("dashboard/admin/", AdminDashboardView.as_view(), name="admin_dashboard"),
    path("dashboard/admin/users/", UserListView.as_view(), name="user_list"),
    path("dashboard/admin/users/<int:pk>/edit/", UserEditView.as_view(), name="user_edit"),
    path("dashboard/admin/users/<int:pk>/delete/", UserDeleteView.as_view(), name="user_delete"),
    path("dashboard/admin/users/<int:pk>/library/<int:item_id>/revoke/",
         RevokePurchaseView.as_view(), name="revoke_purchase"),
]
