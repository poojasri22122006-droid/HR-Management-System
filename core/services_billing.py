"""Subscription lifecycle: subscribe / change plan / cancel, invoice creation and
seat-limit checks. Transactional; emits audit entries."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import audit, billing
from .models import Employee, Invoice, Subscription


def seat_usage(organization):
    """Active employees vs. the plan's seat limit (0 = unlimited)."""
    used = Employee.all_objects.filter(organization=organization,
                                       status=Employee.Status.ACTIVE).count()
    limit = organization.seats or 0
    return {"used": used, "limit": limit, "unlimited": limit == 0,
            "remaining": None if limit == 0 else max(limit - used, 0),
            "over": limit != 0 and used > limit}


def can_add_employee(organization):
    usage = seat_usage(organization)
    return usage["unlimited"] or usage["used"] < usage["limit"]


def _next_invoice_number(organization):
    count = Invoice.objects.filter(organization=organization).count() + 1
    return f"INV-{organization.pk:04d}-{count:05d}"


@transaction.atomic
def subscribe(organization, plan_code, actor=None):
    """Move an organization onto a plan: charge via the gateway, record a paid
    invoice, and update the subscription + the organization's plan/seats."""
    plan = billing.get_plan(plan_code)
    if plan is None:
        raise ValidationError("Unknown plan.")
    gateway = billing.get_gateway()
    today = timezone.localdate()
    period_end = today + timedelta(days=30)

    if plan["price"] > 0:
        result = gateway.charge(organization, plan_code, plan["price"])
        if not result.get("paid"):
            raise ValidationError("Payment could not be completed.")
        ref = result.get("ref", "")
    else:
        ref = ""

    sub, _ = Subscription.objects.select_for_update().get_or_create(organization=organization)
    sub.plan = plan_code
    sub.seats = plan["seats"]
    sub.status = Subscription.Status.ACTIVE
    sub.cancel_at_period_end = False
    sub.period_start = today
    sub.period_end = period_end
    sub.provider = gateway.name
    sub.provider_ref = ref
    sub.save()

    organization.plan = plan_code
    organization.seats = plan["seats"]
    organization.save(update_fields=["plan", "seats"])

    if plan["price"] > 0:
        Invoice.objects.create(
            organization=organization, number=_next_invoice_number(organization),
            plan=plan_code, amount=plan["price"], currency=organization.currency,
            period_start=today, period_end=period_end,
            status=Invoice.Status.PAID, paid_at=timezone.now())

    audit.record("subscribed", organization, changes={"plan": ["", plan_code]}, actor=actor)
    return sub


@transaction.atomic
def cancel(organization, actor=None):
    sub = Subscription.objects.select_for_update().filter(organization=organization).first()
    if not sub:
        raise ValidationError("No active subscription.")
    sub.cancel_at_period_end = True
    sub.status = Subscription.Status.CANCELED
    sub.save(update_fields=["cancel_at_period_end", "status", "updated_at"])
    audit.record("subscription_canceled", organization, actor=actor)
    return sub
