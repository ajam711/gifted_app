from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from gifts import account_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", account_views.LoginView.as_view(), name="login"),
    path("login/google/", account_views.google_start, name="google_start"),
    path(
        "login/google/callback/", account_views.google_callback, name="google_callback"
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("gifts.urls")),
]
