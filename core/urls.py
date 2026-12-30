from django.urls import path, re_path

from .views import ats, billing, dashboard, mfa, payroll, perf, portal, records, signup, workflow

urlpatterns = [
    path("signup/", signup.signup, name="signup"),
    path("", dashboard.dashboard, name="dashboard"),
    path("healthz/", dashboard.healthz, name="healthz"),
    path("readyz/", dashboard.readyz, name="readyz"),

    path("portal/", portal.portal, name="portal"),
    path("portal/request-leave/", portal.apply_leave, name="apply_leave"),
    re_path(r"^portal/check-(?P<direction>in|out)/$", portal.clock, name="clock"),
    path("team/", portal.team, name="team"),
    path("employees/<int:pk>/profile/", portal.employee_detail, name="employee_detail"),
    path("employees/<int:pk>/invite/", portal.invite, name="invite"),
    path("payroll/<int:pk>/payslip/", portal.payslip, name="payslip"),
    path("payroll/<int:pk>/payslip.pdf", portal.payslip_pdf, name="payslip_pdf"),

    path("search/", workflow.search, name="search"),
    # --- Applicant tracking ---
    path("jobs/", ats.jobs, name="jobs"),
    path("jobs/new/", ats.job_form, name="job_create"),
    path("jobs/<int:pk>/", ats.job_detail, name="job_detail"),
    path("jobs/<int:pk>/edit/", ats.job_form, name="job_edit"),
    path("jobs/<int:pk>/close/", ats.job_close, name="job_close"),
    path("jobs/<int:pk>/add-candidate/", ats.add_candidate, name="add_candidate"),
    path("applications/<int:pk>/", ats.application_detail, name="application_detail"),
    path("applications/<int:pk>/move/", ats.move_application, name="move_application"),
    path("applications/<int:pk>/rate/", ats.rate_application_view, name="rate_application"),
    path("applications/<int:pk>/note/", ats.add_note_view, name="add_application_note"),
    path("applications/<int:pk>/interview/", ats.schedule_interview_view, name="schedule_interview"),
    path("applications/<int:pk>/hire/", ats.hire_view, name="hire_application"),
    path("interviews/<int:pk>/feedback/", ats.feedback_view, name="interview_feedback"),

    # --- Performance management ---
    path("performance/", perf.cycles, name="cycles"),
    path("performance/new/", perf.cycle_form, name="cycle_create"),
    path("performance/<int:pk>/", perf.cycle_detail, name="cycle_detail"),
    path("performance/<int:pk>/launch/", perf.launch_cycle_view, name="launch_cycle"),
    path("performance/<int:pk>/close/", perf.close_cycle_view, name="close_cycle"),
    path("my-reviews/", perf.my_reviews, name="my_reviews"),
    path("reviews/<int:pk>/", perf.review_detail, name="review_detail"),
    path("reviews/<int:pk>/edit/", perf.review_edit, name="review_edit"),
    path("reviews/<int:pk>/acknowledge/", perf.acknowledge_review_view, name="acknowledge_review"),
    path("goals/", perf.goals, name="goals"),
    path("goals/new/", perf.goal_form, name="goal_create"),
    path("goals/<int:pk>/edit/", perf.goal_form, name="goal_edit"),

    # --- India payroll (statutory) ---
    path("payroll/compliance/", payroll.compliance_register, name="compliance_register"),
    path("payroll/filings/", payroll.filings, name="filings"),
    path("payroll/filings/challans.pdf", payroll.challan_pdf, name="challan_pdf"),
    path("payroll/form16/<int:pk>/", payroll.form16_pdf, name="form16_pdf"),
    path("employees/<int:pk>/statutory/", payroll.statutory_profile_edit, name="statutory_profile"),

    # --- Billing ---
    path("billing/", billing.overview, name="billing"),
    path("billing/plans/", billing.plans, name="billing_plans"),
    path("billing/checkout/<str:plan_code>/", billing.checkout, name="billing_checkout"),
    path("billing/cancel/", billing.cancel_plan, name="billing_cancel"),
    path("billing/invoices/", billing.invoices, name="billing_invoices"),

    path("reports/", workflow.reports, name="reports"),
    path("directory/", workflow.directory, name="directory"),
    path("org-chart/", workflow.org_chart, name="org_chart"),
    path("announcements/", workflow.announcements_feed, name="announcements"),
    path("notifications/", workflow.notifications, name="notifications"),
    path("notifications/read/", workflow.notifications_read, name="notifications_read"),

    path("onboarding/", workflow.checklists, name="checklists"),
    path("onboarding/assign/", workflow.assign_checklist_view, name="assign_checklist"),
    path("onboarding/item/<int:pk>/toggle/", workflow.toggle_checklist, name="toggle_checklist"),

    path("portal/regularize/", workflow.request_regularization, name="request_regularization"),
    path("records/regularizations/", workflow.regularizations, name="regularizations_list"),
    path("regularizations/<int:pk>/<str:decision>/", workflow.decide_regularization_view, name="decide_regularization"),

    path("employees/<int:pk>/documents/add/", workflow.upload_document, name="upload_document"),
    path("documents/<int:pk>/download/", workflow.download_document, name="download_document"),
    path("documents/<int:pk>/delete/", workflow.delete_document, name="delete_document"),

    path("security/", mfa.status, name="mfa_status"),
    path("security/verify/", mfa.verify, name="mfa_verify"),
    path("security/setup/", mfa.setup, name="mfa_setup"),
    path("security/disable/", mfa.disable, name="mfa_disable"),

    path("leaves/<int:pk>/decision/<str:decision>/", records.decide_leave, name="decide_leave"),
    path("leaves/<int:pk>/cancel/", records.cancel_leave, name="cancel_leave"),
    path("payroll/run/", records.payroll_run, name="payroll_run"),
    path("payroll/<int:pk>/pay/", records.pay_record, name="pay_record"),

    path("records/<str:section>/", records.records, name="records"),
    path("records/<str:section>/export/", records.export_records, name="export_records"),
    path("records/<str:section>/add/", records.edit_record, name="edit_record"),
    path("records/<str:section>/<int:pk>/edit/", records.edit_record, name="edit_record"),
    path("records/<str:section>/<int:pk>/delete/", records.delete_record, name="delete_record"),
]
