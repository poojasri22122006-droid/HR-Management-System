"""Plan catalog and a pluggable payment gateway.

The default gateway is ``manual`` (it records a paid invoice immediately), so the
whole billing flow works end-to-end with no external keys. A real provider
(Razorpay for India) slots in behind the same interface once keys are set.
"""
from decimal import Decimal

from django.conf import settings

# Prices are per month, in INR. Seats of 0 means unlimited.
PLAN_CATALOG = {
    "free": {
        "name": "Free", "price": Decimal("0"), "seats": 10, "highlighted": False,
        "blurb": "For tiny teams getting started.",
        "features": ["Up to 10 employees", "Core HR & org chart", "Leave & attendance",
                     "Company directory", "Email support"],
    },
    "growth": {
        "name": "Growth", "price": Decimal("2499"), "seats": 50, "highlighted": True,
        "blurb": "For growing companies that run on process.",
        "features": ["Up to 50 employees", "Everything in Free", "Payroll & payslips",
                     "Recruiting (ATS)", "Performance & goals", "Read-only REST API"],
    },
    "enterprise": {
        "name": "Enterprise", "price": Decimal("5999"), "seats": 0, "highlighted": False,
        "blurb": "For scale, security and control.",
        "features": ["Unlimited employees", "Everything in Growth", "Priority support",
                     "Audit-log export", "SSO (coming soon)", "Dedicated onboarding"],
    },
}


def get_plan(code):
    return PLAN_CATALOG.get(code)


def plans():
    return [{"code": code, **info} for code, info in PLAN_CATALOG.items()]


class ManualGateway:
    """Simulates an instant successful charge. Used when no provider is configured."""
    name = "manual"

    def charge(self, organization, plan_code, amount):
        # No external call; the caller records a paid invoice.
        return {"ref": f"manual-{organization.pk}-{plan_code}", "paid": True}


class RazorpayGateway:
    """Placeholder for the real Razorpay integration (India). Activated when
    RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are configured; the actual API calls are
    intentionally left as a documented stub."""
    name = "razorpay"

    def charge(self, organization, plan_code, amount):  # pragma: no cover - needs live keys
        raise NotImplementedError(
            "Razorpay is configured but the live charge flow is not implemented in this build.")


def get_gateway():
    if getattr(settings, "RAZORPAY_KEY_ID", "") and getattr(settings, "RAZORPAY_KEY_SECRET", ""):
        return RazorpayGateway()
    return ManualGateway()
