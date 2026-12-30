"""Built-in roles. Each is a Django group, created after `migrate`.

A role's permissions are set only when the group has none, so changes an
administrator makes later are never overwritten.
"""
CRUD = ("view", "add", "change", "delete")


def _crud(*models):
    return [f"{action}_{model}" for model in models for action in CRUD]


HR_ADMIN = "HR Admin"
HR_OFFICER = "HR Officer"
PAYROLL_OFFICER = "Payroll Officer"
AUDITOR = "Auditor"
RECRUITER = "Recruiter"

ROLES = {
    HR_ADMIN: _crud("employee", "department", "attendance", "leaverequest", "payroll", "holiday",
                    "employeedocument", "announcement", "paycomponent", "salarycomponent",
                    "checklisttemplate", "employeechecklist", "attendanceregularization",
                    "jobposting", "candidate", "application", "interview", "applicationnote",
                    "reviewcycle", "goal", "review")
    + ["view_salary", "decide_leaverequest", "view_auditlog", "decide_regularization",
       "manage_recruitment", "manage_review_cycle", "view_team_reviews"],
    # Day-to-day people operations. Deliberately cannot see any pay data.
    HR_OFFICER: ["view_employee", "view_department", "view_holiday", "decide_leaverequest",
                 "decide_regularization", "view_employeedocument", "add_employeedocument",
                 "view_announcement", "add_announcement", "change_announcement",
                 "view_employeechecklist", "change_employeechecklist", "add_employeechecklist",
                 "view_attendanceregularization",
                 "view_reviewcycle", "view_review", "view_goal", "view_team_reviews"]
    + _crud("attendance", "leaverequest"),
    PAYROLL_OFFICER: ["view_employee", "view_department", "view_salary", "view_holiday",
                      "view_paycomponent", "view_salarycomponent", "change_salarycomponent",
                      "add_salarycomponent", "delete_salarycomponent"] + _crud("payroll")
    + ["view_paycomponent", "add_paycomponent", "change_paycomponent"],
    AUDITOR: ["view_employee", "view_department", "view_attendance", "view_leaverequest", "view_payroll",
              "view_salary", "view_holiday", "view_auditlog", "view_employeedocument",
              "view_announcement", "view_employeechecklist", "view_attendanceregularization",
              "view_paycomponent", "view_salarycomponent",
              "view_jobposting", "view_candidate", "view_application", "view_interview",
              "view_reviewcycle", "view_review", "view_goal"],
    # Owns hiring. Can create employees so a hired candidate becomes an employee.
    RECRUITER: ["view_department", "view_employee", "add_employee", "change_employee",
                "view_employeechecklist", "add_employeechecklist", "change_employeechecklist",
                "manage_recruitment"]
    + _crud("jobposting", "candidate", "application", "interview", "applicationnote"),
}


def sync_roles(sender, using="default", **kwargs):
    from django.contrib.auth.models import Group, Permission
    for name, codenames in ROLES.items():
        group, _ = Group.objects.using(using).get_or_create(name=name)
        if not group.permissions.exists():
            group.permissions.set(Permission.objects.using(using).filter(
                content_type__app_label="core", codename__in=codenames))
