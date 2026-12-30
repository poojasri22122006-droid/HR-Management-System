from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    # One sign-in page, so lockout and MFA cannot be sidestepped through the admin.
    path("admin/login/", RedirectView.as_view(pattern_name="login", query_string=True)),
    path("admin/", admin.site.urls),
    path("login/", auth.LoginView.as_view(template_name="core/login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("password/change/", auth.PasswordChangeView.as_view(
        template_name="core/password_form.html", extra_context={"title": "Change password", "section": "security"}),
        name="password_change"),
    path("password/change/done/", RedirectView.as_view(pattern_name="mfa_status"), name="password_change_done"),
    path("password/reset/", auth.PasswordResetView.as_view(
        template_name="core/password_reset.html", email_template_name="core/password_reset_email.txt",
        subject_template_name="core/password_reset_subject.txt"), name="password_reset"),
    path("password/reset/sent/", auth.PasswordResetDoneView.as_view(
        template_name="core/password_message.html", extra_context={"title": "Check your email", "message":
            "If an account exists for that address, a link to choose a new password is on its way."}),
        name="password_reset_done"),
    path("password/set/<uidb64>/<token>/", auth.PasswordResetConfirmView.as_view(
        template_name="core/password_set.html"), name="password_reset_confirm"),
    path("password/set/done/", auth.PasswordResetCompleteView.as_view(
        template_name="core/password_message.html", extra_context={"title": "Password saved", "message":
            "You can now sign in with your new password."}), name="password_reset_complete"),
    path("api/", include("core.api")),
    path("", include("core.urls")),
]
