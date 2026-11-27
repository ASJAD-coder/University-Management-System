from django.urls import path
from rest_framework.routers import DefaultRouter

from .api_views import (
    ChangePasswordView,
    CurrentUserView,
    GoogleLinkInitiationView,
    LoginView,
    LogoutView,
    StaffUserViewSet,
)

router = DefaultRouter()
router.register("staff", StaffUserViewSet, basename="staff")

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", CurrentUserView.as_view(), name="auth-me"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path(
        "auth/google/link/",
        GoogleLinkInitiationView.as_view(),
        name="auth-google-link",
    ),
    *router.urls,
]
