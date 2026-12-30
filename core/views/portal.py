"""Pages for employees and managers, plus the employee profile."""
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import services
from ..forms import EmployeeLeaveForm
from ..models import Employee, LeaveRequest, Payroll
from ..policies import (
    can_edit_employee,
    can_manage_documents,
    can_view_employee,
    can_view_payroll,
    can_view_salary,
    has_team,
    is_self,
    profile_for,
)
from .records import error_text


def render_profile(request, employee):
    user, today = request.user, timezone.localdate()
    own = is_self(user, employee)
    pay = can_view_payroll(user, employee)
    return render(request, "core/detail.html", {
        "employee": employee, "own": own, "section": "portal" if own else "employees",
        "attendance": employee.attendance.all()[:10],
        "leaves": employee.leaves.all()[:10], "balances": services.leave_balances(employee),
        "show_salary": can_view_salary(user, employee), "show_payroll": pay,
        "payroll": employee.payroll.all()[:12] if pay else [],
        "today_record": employee.attendance.filter(date=today).first() if own else None, "today": today,
        "can_edit": can_edit_employee(user, employee),
        "can_invite": user.has_perm("core.change_employee") and not own and employee.status == "active"
                      and (employee.user is None or not employee.user.has_usable_password()),
        "documents": _visible_documents(user, employee, own),
        "can_add_document": can_manage_documents(user, employee),
        "can_delete_document": user.has_perm("core.delete_employeedocument"),
        "checklists": employee.checklists.prefetch_related("items") if user.has_perm("core.view_employeechecklist") else [],
        "salary_components": employee.salary_components.select_related("component") if can_view_salary(user, employee) else [],
    })


def _visible_documents(user, employee, own):
    docs = employee.documents.all()
    if user.has_perm("core.view_employeedocument"):
        return docs
    if own:
        return docs.filter(visible_to_employee=True)
    return docs.none()


@login_required
def employee_detail(request, pk):
    employee = get_object_or_404(Employee.objects.select_related("department", "manager", "user"), pk=pk)
    if not can_view_employee(request.user, employee):
        raise PermissionDenied
    return render_profile(request, employee)


def needs_profile(view):
    """Pass the signed-in user's own employee record, or explain that there is none."""
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        employee = profile_for(request.user)
        if employee is None:
            if request.user.has_perm("core.view_employee"):
                return redirect("dashboard")
            return render(request, "core/no_profile.html", status=403)
        return view(request, employee, *args, **kwargs)
    return wrapped


@needs_profile
def portal(request, employee):
    return render_profile(request, employee)


@needs_profile
def apply_leave(request, employee):
    form = EmployeeLeaveForm(request.POST or None, employee=employee)
    if request.method == "POST" and form.is_valid():
        services.submit_leave(form.instance)
        messages.success(request, "Leave request submitted for review.")
        return redirect("portal")
    return render(request, "core/form.html", {"form": form, "title": "Request leave", "section": "apply_leave",
        "cancel_url": reverse("portal"), "balances": services.leave_balances(employee)})


@needs_profile
@require_POST
def clock(request, employee, direction):
    try:
        services.clock(employee, direction)
        messages.success(request, f"Checked {direction}.")
    except ValidationError as error:
        messages.error(request, error_text(error))
    return redirect("portal")


@login_required
def team(request):
    if not has_team(request.user):
        raise PermissionDenied
    reports = Employee.objects.filter(manager__user=request.user, status=Employee.Status.ACTIVE).select_related("department")
    today = timezone.localdate()
    on_leave = set(LeaveRequest.objects.filter(employee__in=reports, status="approved", start_date__lte=today,
                                               end_date__gte=today).values_list("employee_id", flat=True))
    return render(request, "core/team.html", {
        "section": "team", "reports": [{"employee": e, "on_leave": e.pk in on_leave} for e in reports],
        "pending": LeaveRequest.objects.filter(employee__in=reports, status="pending").select_related("employee")})


@login_required
def payslip(request, pk):
    payroll = get_object_or_404(Payroll.objects.select_related("employee__department"), pk=pk)
    if not can_view_payroll(request.user, payroll.employee):
        raise PermissionDenied
    lines = list(payroll.lines.all())
    return render(request, "core/payslip.html", {"payroll": payroll, "employee": payroll.employee,
        "earnings": payroll.gross_salary, "deductions_total": payroll.total_deductions,
        "statutory": getattr(payroll, "statutory", None),
        "lines": lines, "section": "payroll"})


@login_required
def payslip_pdf(request, pk):
    payroll = get_object_or_404(Payroll.objects.select_related("employee__department"), pk=pk)
    if not can_view_payroll(request.user, payroll.employee):
        raise PermissionDenied
    from .. import audit
    from ..pdf import render_payslip
    audit.record("accessed", payroll, changes={"payslip": ["", "pdf"]})
    return render_payslip(payroll)


@permission_required("core.change_employee", raise_exception=True)
@require_POST
def invite(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    if is_self(request.user, employee):
        raise PermissionDenied
    try:
        link = services.invite(pk, request.build_absolute_uri)
    except ValidationError as error:
        messages.error(request, error_text(error))
        return redirect("employee_detail", pk=pk)
    # With no mail server, HR passes the link on. It works once, for 24 hours.
    return render(request, "core/invited.html", {"employee": employee, "section": "employees",
                                                 "link": None if settings.EMAIL_ENABLED else link})
