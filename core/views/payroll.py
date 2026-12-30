"""India payroll: statutory compliance register and per-employee statutory setup."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .. import services_filings
from ..forms import PayrollProfileForm
from ..models import Employee, PayrollStatutory
from ..pdf import render_challan_summary, render_form16
from ..services_payroll import statutory_profile


def _month_from_request(request):
    raw = request.GET.get("month")
    if raw:
        try:
            year, month = (int(p) for p in raw.split("-")[:2])
            return date(year, month, 1)
        except (ValueError, TypeError):
            pass
    return timezone.localdate().replace(day=1)


@login_required
def compliance_register(request):
    """Statutory register for a month: PF, ESI, PT and TDS across employees."""
    if not request.user.has_perm("core.view_payroll"):
        raise PermissionDenied
    month = _month_from_request(request)
    rows = (PayrollStatutory.objects.filter(
                payroll__month=month, payroll__organization=request.organization)
            .select_related("payroll__employee").order_by("payroll__employee__employee_id"))
    totals = rows.aggregate(
        pf_ee=Sum("pf_employee"), pf_epf=Sum("pf_employer_epf"), pf_eps=Sum("pf_employer_eps"),
        esi_ee=Sum("esi_employee"), esi_er=Sum("esi_employer"),
        pt=Sum("professional_tax"), tds=Sum("tds"))
    pf_total = (totals["pf_ee"] or 0) + (totals["pf_epf"] or 0) + (totals["pf_eps"] or 0)
    return render(request, "core/payroll/compliance.html", {
        "section": "compliance", "month": month, "rows": rows, "totals": totals,
        "pf_total": pf_total})


@login_required
def statutory_profile_edit(request, pk):
    """Edit an employee's statutory payroll settings (PAN/UAN, regime, PT state…)."""
    if not request.user.has_perm("core.change_employee"):
        raise PermissionDenied
    employee = get_object_or_404(Employee, pk=pk)
    profile = statutory_profile(employee)
    form = PayrollProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Statutory settings saved for {employee.full_name}.")
        return redirect("employee_detail", pk=employee.pk)
    return render(request, "core/payroll/profile_form.html", {
        "section": "employees", "form": form, "employee": employee})


def _fy_from_request(request):
    raw = request.GET.get("fy")
    if raw:
        try:
            return int(raw)
        except (ValueError, TypeError):
            pass
    return services_filings.financial_year_start(timezone.localdate())


@login_required
def filings(request):
    """Payroll filings hub: monthly statutory challans + Form 16 generation."""
    if not request.user.has_perm("core.view_payroll"):
        raise PermissionDenied
    month = _month_from_request(request)
    challans = services_filings.monthly_challans(request.organization, month)
    this_fy = services_filings.financial_year_start(timezone.localdate())
    employees = (Employee.objects.filter(status=Employee.Status.ACTIVE)
                 .select_related("payroll_profile").order_by("employee_id"))
    years = [this_fy, this_fy - 1]
    return render(request, "core/payroll/filings.html", {
        "section": "filings", "month": month, "challans": challans,
        "employees": employees,
        "financial_years": [(y, services_filings.fy_label(y)) for y in years],
        "selected_fy": _fy_from_request(request)})


@login_required
def challan_pdf(request):
    """Download the month's statutory challan summary as a PDF."""
    if not request.user.has_perm("core.view_payroll"):
        raise PermissionDenied
    month = _month_from_request(request)
    data = services_filings.monthly_challans(request.organization, month)
    return render_challan_summary(request.organization, data)


@login_required
def form16_pdf(request, pk):
    """Download an employee's Form 16 (Part B) for a financial year."""
    if not request.user.has_perm("core.view_payroll"):
        raise PermissionDenied
    employee = get_object_or_404(Employee, pk=pk)
    data = services_filings.form16_data(employee, _fy_from_request(request))
    return render_form16(data)
