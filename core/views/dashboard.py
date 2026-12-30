from django.contrib.auth.decorators import login_required
from django.db import connection
from django.db.models import Count, F, Q, Sum
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from ..models import Attendance, Department, Employee, LeaveRequest, Payroll
from .records import money


@login_required
def dashboard(request):
    user = request.user
    if not user.has_perm("core.view_employee"):
        return redirect("portal")
    today = timezone.localdate()
    active = Employee.objects.filter(status=Employee.Status.ACTIVE)
    departments = Department.objects.annotate(total=Count("employees", filter=Q(employees__status="active")))
    context = {
        "section": "dashboard", "today": today, "total": active.count(), "departments": len(departments),
        "distribution": departments,
        "employees": active.select_related("department").order_by("-joined_on", "-pk")[:4],
    }
    from ..services_hr import active_announcements
    context["announcements"] = active_announcements()[:3]
    if user.has_perm("core.view_attendance"):
        context["present"] = Attendance.objects.filter(
            date=today, status__in=["present", "half_day"], employee__status="active").count()
    if user.has_perm("core.view_leaverequest"):
        context["pending"] = LeaveRequest.objects.filter(status="pending").count()
        context["recent"] = LeaveRequest.objects.select_related("employee")[:5]
    if user.has_perm("core.view_payroll"):
        total = Payroll.objects.filter(month=today.replace(day=1)).aggregate(
            net=Sum(F("basic_salary") + F("allowances") - F("deductions")))["net"]
        context["payroll_total"] = money(total or 0)
    return render(request, "core/dashboard.html", context)


def healthz(request):
    """Liveness: the process answers."""
    return JsonResponse({"status": "ok"})


def readyz(request):
    """Readiness: the database answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
