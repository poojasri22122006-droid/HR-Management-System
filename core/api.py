"""Read-only REST API (token auth). Scopes rows to what the caller may see:
HR roles see everyone; an employee sees only their own records."""
from django.urls import path
from rest_framework import serializers, viewsets
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.routers import DefaultRouter

from .models import Attendance, Department, Employee, LeaveRequest, Payroll
from .policies import profile_for


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "description"]


class EmployeeSerializer(serializers.ModelSerializer):
    department = serializers.CharField(source="department.name", read_only=True)
    manager = serializers.CharField(source="manager.full_name", default=None, read_only=True)
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = Employee
        fields = ["id", "employee_id", "full_name", "email", "designation",
                  "department", "manager", "status", "joined_on"]


class AttendanceSerializer(serializers.ModelSerializer):
    employee = serializers.CharField(source="employee.full_name", read_only=True)

    class Meta:
        model = Attendance
        fields = ["id", "employee", "date", "status", "check_in", "check_out"]


class LeaveSerializer(serializers.ModelSerializer):
    employee = serializers.CharField(source="employee.full_name", read_only=True)
    working_days = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = ["id", "employee", "leave_type", "start_date", "end_date",
                  "half_day", "working_days", "status"]

    def get_working_days(self, obj):
        return float(obj.working_days())


class PayrollSerializer(serializers.ModelSerializer):
    employee = serializers.CharField(source="employee.full_name", read_only=True)
    gross_salary = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    net_salary = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Payroll
        fields = ["id", "employee", "month", "basic_salary", "allowances",
                  "deductions", "gross_salary", "net_salary", "paid"]


class ScopedViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    view_perm = None  # e.g. "core.view_employee"
    own_field = "employee"

    def base_queryset(self):
        raise NotImplementedError

    def get_queryset(self):
        user = self.request.user
        qs = self.base_queryset()
        if self.view_perm and user.has_perm(self.view_perm):
            return qs
        profile = profile_for(user)
        if profile is None:
            raise PermissionDenied("This account is not linked to an employee.")
        lookup = profile.pk if self.own_field == "pk" else profile
        return qs.filter(**{self.own_field: lookup})


class EmployeeViewSet(ScopedViewSet):
    serializer_class = EmployeeSerializer
    view_perm = "core.view_employee"
    own_field = "pk"

    def base_queryset(self):
        return Employee.objects.select_related("department", "manager").order_by("employee_id")


class DepartmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DepartmentSerializer
    permission_classes = [IsAuthenticated]
    queryset = Department.objects.all().order_by("name")


class AttendanceViewSet(ScopedViewSet):
    serializer_class = AttendanceSerializer
    view_perm = "core.view_attendance"

    def base_queryset(self):
        return Attendance.objects.select_related("employee").order_by("-date")


class LeaveViewSet(ScopedViewSet):
    serializer_class = LeaveSerializer
    view_perm = "core.view_leaverequest"

    def base_queryset(self):
        return LeaveRequest.objects.select_related("employee").order_by("-start_date")


class PayrollViewSet(ScopedViewSet):
    serializer_class = PayrollSerializer
    view_perm = "core.view_payroll"

    def base_queryset(self):
        return Payroll.objects.select_related("employee").order_by("-month")


router = DefaultRouter()
router.register("employees", EmployeeViewSet, basename="api-employee")
router.register("departments", DepartmentViewSet, basename="api-department")
router.register("attendance", AttendanceViewSet, basename="api-attendance")
router.register("leave", LeaveViewSet, basename="api-leave")
router.register("payroll", PayrollViewSet, basename="api-payroll")

urlpatterns = router.urls + [path("token/", obtain_auth_token, name="api-token")]
