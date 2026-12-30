"""Billing: plan overview, pricing/upgrade, checkout and invoices. Owner-only."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .. import billing as catalog
from ..models import Subscription
from ..policies import can_manage_billing
from ..services_billing import cancel, seat_usage, subscribe


def _require_owner(request):
    if not can_manage_billing(request.user):
        raise PermissionDenied
    if getattr(request, "organization", None) is None:
        raise PermissionDenied
    return request.organization


@login_required
def overview(request):
    org = _require_owner(request)
    sub = Subscription.objects.filter(organization=org).first()
    plan = catalog.get_plan(org.plan) or catalog.get_plan("free")
    return render(request, "core/billing/overview.html", {
        "section": "billing", "org": org, "sub": sub, "plan": plan,
        "usage": seat_usage(org), "invoices": org.invoices.all()[:6]})


@login_required
def plans(request):
    org = _require_owner(request)
    return render(request, "core/billing/plans.html", {
        "section": "billing", "org": org, "plans": catalog.plans(), "current": org.plan})


@require_POST
@login_required
def checkout(request, plan_code):
    org = _require_owner(request)
    try:
        subscribe(org, plan_code, actor=request.user)
    except ValidationError as e:
        messages.error(request, e.messages[0])
        return redirect("billing_plans")
    plan = catalog.get_plan(plan_code)
    messages.success(request, f"You're now on the {plan['name']} plan.")
    return redirect("billing")


@require_POST
@login_required
def cancel_plan(request):
    org = _require_owner(request)
    try:
        cancel(org, actor=request.user)
    except ValidationError as e:
        messages.error(request, e.messages[0])
    else:
        messages.success(request, "Your subscription will not renew.")
    return redirect("billing")


@login_required
def invoices(request):
    org = _require_owner(request)
    return render(request, "core/billing/invoices.html", {
        "section": "billing", "org": org, "invoices": org.invoices.all()})
