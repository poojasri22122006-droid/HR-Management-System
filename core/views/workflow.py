"""Views for the product modules: reports, directory, org chart, onboarding
checklists, attendance regularization, notifications, documents, announcements."""
from collections import OrderedDict
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import audit
from ..forms import EmployeeDocumentForm, RegularizationForm
from ..models import (
    Attendance,
    AttendanceRegularization,
    ChecklistTemplate,
    Department,
    Employee,
    EmployeeChecklist,
    EmployeeChecklistItem,
    EmployeeDocument,
    LeaveRequest,
    Payroll,
)
from ..policies import can_view_document, is_self, profile_for
from ..services_hr import (
    assign_checklist,
    decide_regularization,
    mark_notifications_read,
    submit_regularization,
    toggle_checklist_item,
)
from .records import money

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# --- Reports & analytics --------------------------------------------------------

@login_required
def reports(request):
    if not request.user.has_perm("core.view_employee"):
        raise PermissionDenied
    today = timezone.localdate()
    active = Employee.objects.filter(status=Employee.Status.ACTIVE)
    by_dept = list(Department.objects.annotate(
        n=Count("employees", filter=Q(employees__status="active"))).values_list("name", "n"))
    by_dept = [(n[:10], c) for n, c in by_dept if c]
    # Headcount growth: cumulative active joiners over last 6 months.
    joiners, headcount = [], []
    for i in range(5, -1, -1):
        m = (today.replace(day=1) - timezone.timedelta(days=30 * i))
        start = m.replace(day=1)
        nxt = (start.replace(day=28) + timezone.timedelta(days=4)).replace(day=1)
        joiners.append((MONTHS[start.month - 1], Employee.objects.filter(joined_on__gte=start, joined_on__lt=nxt).count()))
        headcount.append((MONTHS[start.month - 1],
                          Employee.objects.filter(joined_on__lt=nxt).exclude(left_on__lt=start).count()))
    # Leave utilisation by type (approved days this year).
    year_start = date(today.year, 1, 1)
    leave_rows = []
    for key, label in LeaveRequest.Type.choices:
        days = sum(r.working_days() for r in LeaveRequest.objects.filter(
            leave_type=key, status=LeaveRequest.Status.APPROVED, start_date__gte=year_start))
        leave_rows.append((label[:8], float(days)))
    # Attendance mix over the last 30 days.
    since = today - timezone.timedelta(days=30)
    att = dict(Attendance.objects.filter(date__gte=since).values_list("status").annotate(n=Count("id")))
    att_rows = [(dict(Attendance.Status.choices)[k][:8], att.get(k, 0)) for k in Attendance.Status.values if att.get(k)]
    # Payroll cost by department this month.
    month = today.replace(day=1)
    pay = Payroll.objects.filter(month=month).select_related("employee__department")
    cost = OrderedDict()
    for p in pay:
        cost[p.employee.department.name[:10]] = cost.get(p.employee.department.name[:10], 0) + float(p.net_salary)
    payroll_cost = sorted(cost.items(), key=lambda kv: -kv[1])[:6]
    return render(request, "core/reports.html", {
        "section": "reports", "active": active.count(),
        "attrition": Employee.objects.filter(left_on__gte=year_start).count(),
        "avg_tenure": _avg_tenure(active), "pending_leave": LeaveRequest.objects.filter(status="pending").count(),
        "by_dept": by_dept, "joiners": joiners, "headcount": headcount, "leave_rows": leave_rows,
        "att_rows": att_rows, "payroll_cost": payroll_cost,
        "payroll_total": money(sum(p.net_salary for p in pay)), "can_salary": request.user.has_perm("core.view_salary"),
    })


def _avg_tenure(active):
    today = timezone.localdate()
    days = [(today - e.joined_on).days for e in active]
    return round(sum(days) / len(days) / 365, 1) if days else 0


@login_required
def search(request):
    """Global search box in the top bar: HR goes to the employee list, everyone
    else to the company directory."""
    q = request.GET.get("q", "").strip()
    if request.user.has_perm("core.view_employee"):
        return redirect(f"{reverse('records', args=['employees'])}?q={q}")
    return redirect(f"{reverse('directory')}?q={q}")


# --- Company directory ----------------------------------------------------------

@login_required
def directory(request):
    q = request.GET.get("q", "").strip()[:100]
    people = Employee.objects.filter(status=Employee.Status.ACTIVE).select_related("department", "manager")
    if q:
        people = people.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) |
                               Q(designation__icontains=q) | Q(department__name__icontains=q))
    return render(request, "core/directory.html", {"section": "directory", "people": people, "query": q})


# --- Org chart ------------------------------------------------------------------

@login_required
def org_chart(request):
    if not request.user.has_perm("core.view_employee"):
        raise PermissionDenied
    people = list(Employee.objects.filter(status=Employee.Status.ACTIVE).select_related("department"))
    children = {}
    for e in people:
        children.setdefault(e.manager_id, []).append(e)
    roots = children.get(None, [])

    def node(emp):
        return {"emp": emp, "children": [node(c) for c in children.get(emp.pk, [])]}

    return render(request, "core/org_chart.html", {"section": "org", "roots": [node(r) for r in roots],
                                                    "orphaned": not roots and bool(people)})


# --- Onboarding / offboarding checklists ----------------------------------------

@login_required
def checklists(request):
    if not request.user.has_perm("core.view_employeechecklist"):
        raise PermissionDenied
    items = EmployeeChecklist.objects.select_related("employee", "template").prefetch_related("items")
    return render(request, "core/checklists.html", {
        "section": "checklists", "checklists": items,
        "templates": ChecklistTemplate.objects.filter(active=True),
        "candidates": Employee.objects.filter(status=Employee.Status.ACTIVE).order_by("first_name"),
        "can_manage": request.user.has_perm("core.change_employeechecklist"),
    })


@require_POST
@login_required
def assign_checklist_view(request):
    if not request.user.has_perm("core.add_employeechecklist"):
        raise PermissionDenied
    employee = get_object_or_404(Employee, pk=request.POST.get("employee"))
    template = get_object_or_404(ChecklistTemplate, pk=request.POST.get("template"), active=True)
    assign_checklist(employee, template)
    messages.success(request, f"{template.get_stage_display()} checklist assigned to {employee.full_name}.")
    return redirect("checklists")


@require_POST
@login_required
def toggle_checklist(request, pk):
    if not request.user.has_perm("core.change_employeechecklist"):
        raise PermissionDenied
    item = get_object_or_404(EmployeeChecklistItem, pk=pk)
    toggle_checklist_item(request.user, item)
    return redirect("checklists")


# --- Attendance regularization --------------------------------------------------

@login_required
def request_regularization(request):
    employee = profile_for(request.user)
    if employee is None:
        raise PermissionDenied
    form = RegularizationForm(request.POST or None, employee=employee)
    if request.method == "POST" and form.is_valid():
        try:
            submit_regularization(form.instance)
        except ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, "Attendance correction submitted for approval.")
            return redirect("portal")
    return render(request, "core/regularize.html", {"form": form, "section": "portal",
                  "title": "Request attendance correction", "cancel_url": "/portal/"})


@require_POST
@login_required
def decide_regularization_view(request, pk, decision):
    if decision not in ("approved", "rejected"):
        raise Http404
    try:
        reg = decide_regularization(request.user, pk, decision)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    else:
        messages.success(request, f"Correction for {reg.employee.full_name} {decision}.")
    return redirect("records", section="regularizations") if request.user.has_perm(
        "core.view_attendanceregularization") else redirect("team")


@login_required
def regularizations(request):
    if not request.user.has_perm("core.view_attendanceregularization"):
        raise PermissionDenied
    status = request.GET.get("status", "pending")
    rows = AttendanceRegularization.objects.select_related("employee")
    if status in AttendanceRegularization.Status.values:
        rows = rows.filter(status=status)
    return render(request, "core/regularizations.html", {"section": "attendance", "rows": rows, "status": status,
                  "can_decide": request.user.has_perm("core.decide_regularization")})


# --- Notifications --------------------------------------------------------------

@login_required
def notifications(request):
    items = list(request.user.notifications.all()[:100])
    mark_notifications_read(request.user)
    return render(request, "core/notifications.html", {"items": items, "section": ""})


@require_POST
@login_required
def notifications_read(request):
    mark_notifications_read(request.user)
    return redirect(request.META.get("HTTP_REFERER") or "dashboard")


# --- Announcements feed ---------------------------------------------------------

@login_required
def announcements_feed(request):
    from ..services_hr import active_announcements
    return render(request, "core/announcements_feed.html",
                  {"announcements": active_announcements(), "section": "", "can_post": request.user.has_perm("core.add_announcement")})


# --- Employee documents ---------------------------------------------------------

@login_required
def upload_document(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    if not request.user.has_perm("core.add_employeedocument") or is_self(request.user, employee):
        raise PermissionDenied
    form = EmployeeDocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        doc = form.instance
        doc.employee = employee
        doc.uploaded_by = request.user
        try:
            doc.full_clean()
        except ValidationError as e:
            for field, errs in e.message_dict.items():
                form.add_error(field if field in form.fields else None, errs)
        else:
            doc.save()  # the audit signal records the creation
            messages.success(request, "Document uploaded.")
            return redirect("employee_detail", pk=pk)
    return render(request, "core/form.html", {"form": form, "section": "employees",
                  "title": f"Upload document · {employee.full_name}", "multipart": True,
                  "cancel_url": f"/employees/{pk}/profile/"})


@login_required
def download_document(request, pk):
    doc = get_object_or_404(EmployeeDocument.objects.select_related("employee"), pk=pk)
    if not can_view_document(request.user, doc):
        raise PermissionDenied
    audit.record("accessed", doc)
    try:
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.filename)
    except FileNotFoundError:
        raise Http404 from None


@require_POST
@login_required
def delete_document(request, pk):
    doc = get_object_or_404(EmployeeDocument, pk=pk)
    if not request.user.has_perm("core.delete_employeedocument"):
        raise PermissionDenied
    employee_id = doc.employee_id
    doc.delete()
    messages.success(request, "Document removed.")
    return redirect("employee_detail", pk=employee_id)
