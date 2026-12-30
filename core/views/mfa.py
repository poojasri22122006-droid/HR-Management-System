"""Second sign-in factor: authenticator app codes with one-time recovery codes."""
import secrets

import segno
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from django_otp import devices_for_user, user_has_device
from django_otp import login as otp_login
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from .. import audit
from ..forms import MFACodeForm
from ..policies import needs_mfa

RECOVERY_CODES = 8


def check(user, code):
    """The confirmed device that accepts this code, or None. Devices throttle guessing."""
    for device in devices_for_user(user, for_verify=True):
        if device.verify_token(code):
            return device
    return None


@login_required
def verify(request):
    if not user_has_device(request.user):
        return redirect("mfa_setup")
    if request.user.is_verified():
        return redirect("dashboard")
    form = MFACodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        device = check(request.user, form.cleaned_data["code"].replace(" ", "").lower())
        if device:
            otp_login(request, device)
            request.session.cycle_key()
            audit.record("mfa_verified", request.user)
            return redirect("dashboard")
        audit.record("mfa_failed", request.user)
        form.add_error("code", "That code is not valid, or there were too many attempts. Wait a moment and try again.")
    return render(request, "core/mfa_verify.html", {"form": form, "section": "security"})


@login_required
def setup(request):
    user = request.user
    if user_has_device(user):
        return redirect("mfa_status" if user.is_verified() else "mfa_verify")
    device = TOTPDevice.objects.filter(user=user, confirmed=False).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=False)
    form = MFACodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if device.verify_token(form.cleaned_data["code"].replace(" ", "")):
            device.confirmed = True
            device.save()
            StaticDevice.objects.filter(user=user).delete()
            recovery = StaticDevice.objects.create(user=user, name="Recovery codes")
            codes = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]
            for code in codes:
                recovery.token_set.create(token=code)
            otp_login(request, device)
            request.session.cycle_key()
            audit.record("mfa_enabled", user)
            return render(request, "core/mfa_codes.html", {"codes": codes, "section": "security"})
        form.add_error("code", "That code is not valid. Check the time on your phone and try again.")
    from base64 import b32encode
    return render(request, "core/mfa_setup.html", {
        "form": form, "section": "security", "secret": b32encode(device.bin_key).decode(),
        "qr": segno.make(device.config_url).svg_data_uri(scale=5), "required": needs_mfa(user)})


@login_required
def status(request):
    return render(request, "core/security.html", {"section": "security", "enabled": user_has_device(request.user),
                                                  "required": needs_mfa(request.user)})


@login_required
@require_POST
def disable(request):
    """Turn MFA off. The middleware guarantees this session already passed it."""
    if check(request.user, request.POST.get("code", "").replace(" ", "").lower()):
        TOTPDevice.objects.filter(user=request.user).delete()
        StaticDevice.objects.filter(user=request.user).delete()
        messages.success(request, "Two-step sign-in is off.")
    else:
        messages.error(request, "That code is not valid.")
    return redirect("mfa_status")
