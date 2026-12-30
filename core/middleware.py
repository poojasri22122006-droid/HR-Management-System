import ipaddress
import uuid

from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

from . import context, tenancy
from .policies import needs_mfa

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'none'", "script-src 'self'", "style-src 'self'", "img-src 'self' data:",
    "font-src 'self'", "connect-src 'self'", "form-action 'self'", "base-uri 'none'", "frame-ancestors 'none'",
])


class RequestContextMiddleware:
    """Give each request an ID, resolve the real client address, publish both."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = uuid.uuid4().hex
        self.resolve_client_ip(request)
        token = context.set_request(request)
        try:
            response = self.get_response(request)
        finally:
            context.reset_request(token)
        response["X-Request-ID"] = request.request_id
        return response

    @staticmethod
    def resolve_client_ip(request):
        # Each trusted proxy appends one address, so count from the right.
        # Anything further left was supplied by the client and can be forged.
        count = settings.TRUSTED_PROXY_COUNT
        if not count:
            return
        chain = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")]
        if len(chain) < count:
            return
        try:
            request.META["REMOTE_ADDR"] = str(ipaddress.ip_address(chain[-count]))
        except ValueError:
            pass


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        # HR pages hold personal data: keep them out of browser and proxy caches.
        response.setdefault("Cache-Control", "no-store, private")
        return response


class MFAMiddleware:
    """Hold a signed-in user at the second factor until it is verified."""

    allowed = ("mfa_verify", "mfa_setup", "logout", "healthz", "readyz")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated and not user.is_verified() and needs_mfa(user):
            if request.path not in {reverse(name) for name in self.allowed}:
                return redirect("mfa_verify")
        return self.get_response(request)


class TenantMiddleware:
    """Resolve the current organization for the request and publish it so model
    managers scope every query to it. Cleared afterwards so nothing leaks between
    requests on a reused worker thread."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.organization = self.resolve(request)
        previous = tenancy.get_current_organization()
        tenancy.set_current_organization(request.organization)
        try:
            return self.get_response(request)
        finally:
            # Restore rather than hard-clear: between real requests `previous` is
            # None (so this clears), but under test it keeps the harness's tenant.
            tenancy.set_current_organization(previous)

    @staticmethod
    def resolve(request):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        # A user's workspace comes from their membership; superusers without one
        # stay unscoped (they can administer every tenant).
        from .models import Membership
        membership = Membership.objects.filter(user=user).select_related("organization").first()
        if membership:
            return membership.organization
        profile = getattr(user, "employee_profile", None)
        return profile.organization if profile else None
