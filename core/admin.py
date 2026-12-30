"""The Django admin manages accounts and roles. HR data is read-only here, so
every change to it goes through the application's business rules."""
from django.contrib import admin

from .models import Attendance, AuditLog, Department, Employee, Holiday, LeaveRequest, Payroll


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Department, Holiday)
class SimpleAdmin(ReadOnlyAdmin):
    search_fields = ["name"]


@admin.register(Employee)
class EmployeeAdmin(ReadOnlyAdmin):
    list_display = ["employee_id", "full_name", "department", "designation", "status"]
    list_filter = ["department", "status"]
    search_fields = ["employee_id", "first_name", "last_name", "email"]

    def get_exclude(self, request, obj=None):
        return [] if request.user.has_perm("core.view_salary") else ["monthly_salary"]


@admin.register(Attendance)
class AttendanceAdmin(ReadOnlyAdmin):
    list_display = ["employee", "date", "status"]
    list_filter = ["date", "status"]


@admin.register(LeaveRequest)
class LeaveRequestAdmin(ReadOnlyAdmin):
    list_display = ["employee", "leave_type", "start_date", "end_date", "status"]
    list_filter = ["status", "leave_type"]


@admin.register(Payroll)
class PayrollAdmin(ReadOnlyAdmin):
    list_display = ["employee", "month", "net_salary", "paid"]
    list_filter = ["month", "paid"]


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ["created_at", "actor_name", "action", "object_type", "object_name", "ip_address"]
    list_filter = ["action", "object_type"]
    search_fields = ["actor_name", "object_name", "request_id"]
