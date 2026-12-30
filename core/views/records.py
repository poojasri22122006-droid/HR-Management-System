"""List, export, add, edit and delete screens, shared by every HR section."""
import csv
import json
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import audit, services
from ..forms import (
    AnnouncementForm,
    AttendanceForm,
    DepartmentForm,
    EmployeeForm,
    HolidayForm,
    LeaveForm,
    PayrollForm,
    PayrollMonthForm,
)
from ..models import Announcement, Attendance, AuditLog, Department, Employee, Holiday, LeaveRequest, Payroll
from ..policies import can_decide_leave, can_edit_employee, can_process_payroll, is_self

PERSON_SEARCH = ["employee__employee_id", "employee__first_name", "employee__last_name"]

CONFIG = {
    "employees": {"model": Employee, "form": EmployeeForm, "title": "Employees", "singular": "employee",
        "description": "Manage your workforce and employee profiles.",
        "columns": ["Employee", "Department", "Designation", "Email", "Status"],
        "search": ["employee_id", "first_name", "last_name", "email", "designation", "department__name"],
        "filters": Employee.Status.choices, "filter_field": "status", "related": ["department"]},
    "departments": {"model": Department, "form": DepartmentForm, "title": "Departments", "singular": "department",
        "description": "Organize teams and departments.",
        "columns": ["Department", "Description", "Active employees"], "search": ["name", "description"]},
    "attendance": {"model": Attendance, "form": AttendanceForm, "title": "Attendance", "singular": "attendance record",
        "description": "Track daily attendance and working status.",
        "columns": ["Employee", "Date", "Status", "In", "Out", "Remarks"], "search": PERSON_SEARCH,
        "filters": Attendance.Status.choices, "filter_field": "status", "related": ["employee"]},
    "leaves": {"model": LeaveRequest, "form": LeaveForm, "title": "Leave requests", "singular": "leave request",
        "description": "Review, approve and reject employee leave requests.",
        "columns": ["Employee", "Type", "Period", "Working days", "Reason", "Status"],
        "search": PERSON_SEARCH + ["reason"], "filters": LeaveRequest.Status.choices, "filter_field": "status",
        "related": ["employee__manager"]},
    "payroll": {"model": Payroll, "form": PayrollForm, "title": "Payroll", "singular": "payroll record",
        "description": "Record monthly salary, allowances, deductions and payment status.",
        "columns": ["Employee", "Month", "Basic", "Allowances", "Deductions", "Net pay", "Status"],
        "search": PERSON_SEARCH, "filters": [("paid", "Paid"), ("unpaid", "Unpaid")], "filter_field": "paid",
        "related": ["employee"]},
    "holidays": {"model": Holiday, "form": HolidayForm, "title": "Holidays", "singular": "holiday",
        "description": "Company holidays. These days are not counted as leave.",
        "columns": ["Date", "Holiday"], "search": ["name"]},
    "announcements": {"model": Announcement, "form": AnnouncementForm, "title": "Announcements", "singular": "announcement",
        "description": "Company-wide notices shown on everyone's dashboard.",
        "columns": ["Title", "Window", "Pinned", "Posted by"], "search": ["title", "body"]},
    "audit": {"model": AuditLog, "form": None, "title": "Audit log", "singular": "entry",
        "description": "Who did what, when and from where. Entries cannot be changed or removed.",
        "columns": ["Time", "Account", "Action", "Record", "Changes", "Address"],
        "search": ["actor_name", "action", "object_type", "object_name", "ip_address", "request_id"]},
}


def money(amount):
    from django.conf import settings
    return f"{settings.CURRENCY_SYMBOL}{amount:,.2f}"


def config(section):
    if section not in CONFIG:
        raise Http404
    return CONFIG[section]


def allowed(user, action, section):
    conf = config(section)
    if action != "view" and conf["form"] is None:
        return False
    return user.has_perm(f"core.{action}_{conf['model']._meta.model_name}")


def section_permission(action):
    """Require the role permission for the section named in the URL."""
    def decorate(view):
        @login_required
        @wraps(view)
        def checked(request, section, *args, **kwargs):
            if not allowed(request.user, action, section):
                raise PermissionDenied
            return view(request, section, *args, **kwargs)
        return checked
    return decorate


def error_text(error):
    return " ".join(error.messages)


def data_for(request, section):
    conf = config(section)
    qs = conf["model"].objects.all()
    if conf.get("related"):
        qs = qs.select_related(*conf["related"])
    if section == "departments":
        qs = qs.annotate(employee_count=Count("employees", filter=Q(employees__status="active"))).order_by("name")
    query = request.GET.get("q", "").replace("\x00", "").strip()[:100]
    if query:
        condition = Q()
        for field in conf["search"]:
            condition |= Q(**{field + "__icontains": query})
        qs = qs.filter(condition)
    status = request.GET.get("status", "")
    if status in dict(conf.get("filters", [])):
        qs = qs.filter(**{conf["filter_field"]: status == "paid" if section == "payroll" else status})
    return qs


def cell(value, badge=None, secondary=None, link=None):
    return {"value": value, "badge": badge, "secondary": secondary, "link": link}


def cells_for(section, obj, holidays=None):
    if section == "employees":
        return [cell(obj.full_name, secondary=obj.employee_id, link=reverse("employee_detail", args=[obj.pk])),
                cell(obj.department.name), cell(obj.designation), cell(obj.email), cell(obj.get_status_display(), obj.status)]
    if section == "departments":
        return [cell(obj.name), cell(obj.description or "—"), cell(obj.employee_count)]
    if section == "holidays":
        return [cell(f"{obj.date:%d %b %Y}"), cell(obj.name)]
    if section == "announcements":
        window = f"{obj.starts_on:%d %b %Y}" + (f" – {obj.expires_on:%d %b %Y}" if obj.expires_on else " →")
        return [cell(obj.title, secondary=obj.body[:60] + ("…" if len(obj.body) > 60 else "")),
                cell(window), cell("Pinned" if obj.pinned else "—", "leave" if obj.pinned else None),
                cell(obj.posted_by.get_full_name() if obj.posted_by else "—")]
    if section == "audit":
        changes = "; ".join(f"{key}: {json.dumps(pair[0], ensure_ascii=False)} → {json.dumps(pair[1], ensure_ascii=False)}"
                            for key, pair in obj.changes.items())
        return [cell(f"{timezone.localtime(obj.created_at):%d %b %Y %H:%M:%S}"), cell(obj.actor_name or "—"),
                cell(obj.action.replace("_", " ").capitalize()), cell(obj.object_name or "—", secondary=obj.object_type),
                cell(changes or "—"), cell(obj.ip_address or "—")]
    name = cell(obj.employee.full_name, secondary=obj.employee.employee_id,
                link=reverse("employee_detail", args=[obj.employee_id]))
    if section == "attendance":
        return [name, cell(f"{obj.date:%d %b %Y}"), cell(obj.get_status_display(), obj.status),
                cell(f"{obj.check_in:%H:%M}" if obj.check_in else "—"),
                cell(f"{obj.check_out:%H:%M}" if obj.check_out else "—"), cell(obj.remarks or "—")]
    if section == "leaves":
        return [name, cell(obj.get_leave_type_display()), cell(f"{obj.start_date:%d %b %Y} – {obj.end_date:%d %b %Y}"),
                cell(obj.working_days(holidays)), cell(obj.reason), cell(obj.get_status_display(), obj.status)]
    return [name, cell(f"{obj.month:%B %Y}"), cell(money(obj.basic_salary)), cell(money(obj.allowances)),
            cell(money(obj.deductions)), cell(money(obj.net_salary)),
            cell("Paid" if obj.paid else "Unpaid", "paid" if obj.paid else "pending")]


def holidays_for(section):
    return set(Holiday.objects.values_list("date", flat=True)) if section == "leaves" else None


def can_change_record(user, section, obj):
    if section == "employees":
        return can_edit_employee(user, obj)
    if section == "payroll":
        return not obj.paid and can_process_payroll(user, obj.employee)
    if section == "leaves":
        return obj.status == LeaveRequest.Status.PENDING and not is_self(user, obj.employee)
    if section == "attendance":
        return not is_self(user, obj.employee)
    return True


def actions_for(user, section, obj):
    editable = can_change_record(user, section, obj)
    decidable = section == "leaves" and can_decide_leave(user, obj)
    return {
        "edit": editable and allowed(user, "change", section),
        "delete": editable and allowed(user, "delete", section),
        "decide": decidable and obj.status == LeaveRequest.Status.PENDING,
        "cancel": decidable and obj.status == LeaveRequest.Status.APPROVED,
        "pay": section == "payroll" and editable and allowed(user, "change", section),
        "payslip": section == "payroll",
    }


@section_permission("view")
def records(request, section):
    page = Paginator(data_for(request, section), 12).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    holidays = holidays_for(section)
    rows = [{"pk": obj.pk, "cells": cells_for(section, obj, holidays), "actions": actions_for(request.user, section, obj)}
            for obj in page]
    return render(request, "core/records.html", {
        "section": section, "conf": CONFIG[section], "rows": rows, "page": page,
        "query": request.GET.get("q", ""), "status": request.GET.get("status", ""), "params": params.urlencode(),
        "can_add": allowed(request.user, "add", section), "has_actions": section != "audit",
    })


def csv_value(value):
    """Stop a spreadsheet from running exported text as a formula."""
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


@section_permission("view")
def export_records(request, section):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{section}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(CONFIG[section]["columns"])
    holidays = holidays_for(section)
    count = 0  # Stays zero when there is nothing to export.
    for count, obj in enumerate(data_for(request, section).iterator(), 1):  # noqa: B007 (used after the loop)
        writer.writerow([csv_value(f"{c['value']} ({c['secondary']})" if c["secondary"] else c["value"])
                         for c in cells_for(section, obj, holidays)])
    audit.record("exported", name=f"{section}.csv ({count} rows)")
    return response


def save_record(request, section, form):
    if section == "leaves":
        services.submit_leave(form.instance)
        return
    if section == "announcements":
        from ..services_hr import post_announcement
        if form.instance.posted_by_id is None:
            form.instance.posted_by = request.user
        post_announcement(form.instance)
        return
    form.save()
    if section == "employees":
        services.sync_account(form.instance)
    if section == "payroll":
        from ..services_payroll import finalize_payroll
        finalize_payroll(form.instance)



def _seat_available(request):
    """True if the request's organization can add another active employee."""
    org = getattr(request, "organization", None)
    if org is None:
        return True
    from ..services_billing import can_add_employee
    return can_add_employee(org)


def edit_record(request, section, pk=None):
    if pk is None:
        return _edit(request, section)
    return _change(request, section, pk=pk)


@section_permission("add")
def _edit(request, section):
    return _form(request, section, None)


@section_permission("change")
@transaction.atomic
def _change(request, section, pk):
    # Locked, so a payslip cannot be edited while somebody else marks it paid.
    instance = get_object_or_404(CONFIG[section]["model"].objects.select_for_update(), pk=pk)
    if section == "payroll" and instance.paid:
        messages.error(request, "Paid payroll is locked. Correct it with an adjustment in the next month.")
        return redirect("records", section=section)
    if section == "leaves" and instance.status != LeaveRequest.Status.PENDING:
        messages.error(request, "Only pending leave requests can be edited.")
        return redirect("records", section=section)
    if not can_change_record(request.user, section, instance):
        raise PermissionDenied
    return _form(request, section, instance)


def _form(request, section, instance):
    conf = CONFIG[section]
    initial = {"month": timezone.localdate().replace(day=1)} if section == "payroll" and not instance else {}
    form = conf["form"](request.POST or None, instance=instance, initial=initial)
    if request.method == "POST" and form.is_valid():
        employee = getattr(form.instance, "employee", None)
        if section == "employees" and instance is None and not _seat_available(request):
            form.add_error(None, "You've reached your plan's employee limit. "
                                 "Upgrade your plan to add more people.")
        elif employee is not None and is_self(request.user, employee):
            # Use the portal for your own attendance and leave; pay needs a colleague.
            form.add_error("employee", "You cannot create or change your own HR records.")
        else:
            save_record(request, section, form)
            messages.success(request, f"{conf['singular'].capitalize()} {'updated' if instance else 'added'} successfully.")
            return redirect("records", section=section)
    salaries = {}
    if section == "payroll" and request.user.has_perm("core.view_salary"):
        salaries = {str(pk): str(salary) for pk, salary in Employee.objects.values_list("pk", "monthly_salary")}
    return render(request, "core/form.html", {
        "form": form, "section": section, "title": ("Edit " if instance else "Add ") + conf["singular"],
        "cancel_url": reverse("records", args=[section]), "employee_salaries": salaries})


@section_permission("delete")
def delete_record(request, section, pk):
    conf = CONFIG[section]
    obj = get_object_or_404(conf["model"], pk=pk)
    if not can_change_record(request.user, section, obj):
        messages.error(request, "This record is locked or belongs to you, so you cannot delete it.")
        return redirect("records", section=section)
    if request.method == "POST":
        try:
            with transaction.atomic():
                obj.delete()
        except ProtectedError:
            messages.error(request, "This employee has HR history. Set them to Inactive instead of deleting."
                           if section == "employees" else
                           "This department still contains employees. Reassign them before deleting it.")
        except ValidationError as error:
            messages.error(request, error_text(error))
        else:
            messages.success(request, f"{conf['singular'].capitalize()} deleted.")
        return redirect("records", section=section)
    return render(request, "core/delete.html", {"section": section, "obj": obj, "title": f"Delete {conf['singular']}",
        "cancel_url": reverse("records", args=[section]),
        "warning": "Only delete an employee added by mistake. For a leaver, set the status to Inactive."
                   if section == "employees" else ""})


# --- Actions on leave and payroll -----------------------------------------------------

def back(request, fallback):
    """Return to the team page or to HR, whichever the user came from and may open."""
    if request.POST.get("from") == "team":
        return redirect("team")
    return redirect(*fallback) if request.user.has_perm("core.view_leaverequest") else redirect("portal")


@login_required
@require_POST
def decide_leave(request, pk, decision):
    if decision not in ("approved", "rejected"):
        raise Http404
    get_object_or_404(LeaveRequest, pk=pk)
    try:
        services.decide_leave(request.user, pk, decision)
        messages.success(request, f"Leave request {decision}.")
    except ValidationError as error:
        messages.error(request, error_text(error))
    return back(request, ("records", "leaves"))


@login_required
@require_POST
def cancel_leave(request, pk):
    get_object_or_404(LeaveRequest, pk=pk)
    try:
        services.cancel_leave(request.user, pk)
        messages.success(request, "Leave request cancelled.")
    except ValidationError as error:
        messages.error(request, error_text(error))
    return redirect("portal") if request.POST.get("from") == "portal" else back(request, ("records", "leaves"))


@login_required
@require_POST
def pay_record(request, pk):
    payroll = get_object_or_404(Payroll.objects.select_related("employee"), pk=pk)
    if not can_process_payroll(request.user, payroll.employee):
        raise PermissionDenied
    paid, _ = services.mark_paid(request.user, Payroll.objects.filter(pk=pk))
    if paid:
        messages.success(request, "Payroll record marked as paid and locked.")
    else:
        messages.error(request, "This payroll record is already paid.")
    return redirect("records", section="payroll")


@login_required
def payroll_run(request):
    """Generate a month's payroll, or mark the whole month as paid."""
    if not (request.user.has_perm("core.add_payroll") and request.user.has_perm("core.change_payroll")):
        raise PermissionDenied
    form = PayrollMonthForm(request.POST or None, initial={"month": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        month = form.cleaned_data["month"]
        if request.POST.get("action") == "pay":
            done, skipped = services.mark_paid(request.user, Payroll.objects.filter(month=month))
            text = f"{done} record(s) for {month:%B %Y} marked as paid."
            if skipped:
                text += " Your own record was skipped: a colleague must process it."
        else:
            done, skipped = services.generate_payroll(month)
            text = f"{done} record(s) created for {month:%B %Y}."
            if skipped:
                text += f" {skipped} employee(s) skipped: not employed in that month."
        messages.success(request, text)
        return redirect("records", section="payroll")
    return render(request, "core/payroll_run.html", {"form": form, "section": "payroll"})
