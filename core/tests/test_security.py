import re
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from ..models import AuditLog, Employee
from ..views.records import CONFIG
from .base import PASSWORD, HRTestCase


class AccessTests(HRTestCase):
    # section -> what each role may do: v(iew) a(dd)
    MATRIX = {
        "HR Admin": {s: "va" for s in CONFIG} | {"audit": "v"},
        "HR Officer": {"employees": "v", "departments": "v", "holidays": "v", "attendance": "va",
                       "leaves": "va", "announcements": "va"},
        "Payroll Officer": {"employees": "v", "departments": "v", "holidays": "v", "payroll": "va"},
        "Auditor": {s: "v" for s in CONFIG},
        None: {},
    }

    def test_role_matrix(self):
        for role, granted in self.MATRIX.items():
            self.login(self.account(f"u-{role}", *([role] if role else [])))
            for section in CONFIG:
                rights = granted.get(section, "")
                for name, right in (("records", "v"), ("export_records", "v"), ("edit_record", "a")):
                    status = self.client.get(reverse(name, args=[section])).status_code
                    self.assertEqual(status, 200 if right in rights else 403, (role, section, name))

    def test_every_page_requires_sign_in(self):
        for path in ("/", "/portal/", "/team/", "/security/", "/payroll/run/", "/payroll/1/payslip/",
                     "/employees/1/profile/", *(f"/records/{s}/" for s in CONFIG)):
            self.assertEqual(self.client.get(path).status_code, 302, path)

    def test_profiles_are_private_and_salary_is_need_to_know(self):
        url = reverse("employee_detail", args=[self.worker.pk])
        officer = self.account("officer", "HR Officer")
        cases = ((self.other.user, 403, None), (self.worker.user, 200, True), (self.boss.user, 200, False),
                 (officer, 200, False), (self.hr, 200, True))
        for user, status, salary in cases:
            self.login(user)
            response = self.client.get(url)
            self.assertEqual(response.status_code, status, user)
            if status == 200:
                self.assertEqual("Monthly salary" in response.content.decode(), salary, user)

    def test_staff_flag_alone_grants_nothing(self):
        self.login(self.account("plain-staff", is_staff=True))
        self.assertEqual(self.client.get(reverse("records", args=["payroll"])).status_code, 403)

    def test_own_records_are_off_limits(self):
        me = self.person("E6", self.hr)
        mine = self.payroll(me)
        self.login(self.hr)
        self.post("edit_record", "employees", me.pk, expect=403)
        self.post("edit_record", "payroll", mine.pk, expect=403)
        self.post("pay_record", mine.pk, expect=403)
        self.post("delete_record", "payroll", mine.pk)
        mine.refresh_from_db()
        self.assertFalse(mine.paid)

    def test_admin_cannot_bypass_business_rules(self):
        self.login(self.account("root", is_staff=True, is_superuser=True))
        for model in ("employee", "payroll", "leaverequest", "auditlog", "attendance"):
            self.assertEqual(self.client.get(f"/admin/core/{model}/").status_code, 200)
            self.assertEqual(self.client.get(f"/admin/core/{model}/add/").status_code, 403)


class SignInTests(HRTestCase):
    def sign_in(self, password=PASSWORD, client=None, **extra):
        return (client or self.client).post(reverse("login"), {"username": "worker", "password": password}, **extra)

    def test_sign_in_and_out(self):
        self.assertEqual(self.sign_in().status_code, 302)
        self.assertEqual(self.client.get(reverse("portal")).status_code, 200)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.post("logout")
        self.assertEqual(self.client.get(reverse("portal")).status_code, 302)

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            response = self.sign_in("wrong")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.sign_in().status_code, 429)
        self.assertEqual(self.sign_in(client=Client(REMOTE_ADDR="10.0.0.9")).status_code, 302)
        self.assertTrue(AuditLog.all_objects.filter(action="login_failed", object_name="worker").exists())

    def test_forged_forwarding_header_does_not_evade_lockout(self):
        for n in range(6):
            response = self.sign_in("wrong", HTTP_X_FORWARDED_FOR=f"1.2.3.{n}")
        self.assertEqual(response.status_code, 429)

    @override_settings(TRUSTED_PROXY_COUNT=1)
    def test_only_the_trusted_part_of_the_forwarding_header_counts(self):
        for n in range(6):
            response = self.sign_in("wrong", HTTP_X_FORWARDED_FOR=f"1.2.3.{n}, 9.9.9.9")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(AuditLog.all_objects.filter(action="login_failed").first().ip_address, "9.9.9.9")

    def test_admin_uses_the_same_sign_in_page(self):
        self.assertRedirects(self.client.get("/admin/login/?next=/admin/"), "/login/?next=/admin/")

    def test_open_redirect_is_refused(self):
        response = self.client.post(reverse("login"), {
            "username": "worker", "password": PASSWORD, "next": "https://evil.example/"})
        self.assertEqual(response.url, "/")

    def test_leaver_session_ends(self):
        self.login(self.worker.user)
        user = self.worker.user
        user.is_active = False
        user.save()
        self.assertEqual(self.client.get(reverse("portal")).status_code, 302)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.worker.user, backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(client.post(reverse("clock", args=["in"])).status_code, 403)

    def test_password_reset_does_not_reveal_accounts(self):
        known = self.client.post(reverse("password_reset"), {"email": "worker@example.com"})
        unknown = self.client.post(reverse("password_reset"), {"email": "nobody@example.com"})
        self.assertEqual((known.status_code, known.url), (unknown.status_code, unknown.url))
        self.assertEqual(len(mail.outbox), 1)


class InviteTests(HRTestCase):
    def test_invitation_sets_a_password_once(self):
        new = self.person("E6", email="new@example.com")
        self.login(self.hr)
        page = self.post("invite", new.pk, expect=200).content.decode()
        link = re.search(r"http://testserver(/password/set/[^<]+)", page).group(1)
        guest = Client()
        form = guest.get(link, follow=True)
        chosen = "Quiet-River-92"
        saved = guest.post(form.redirect_chain[-1][0], {"new_password1": chosen, "new_password2": chosen})
        self.assertEqual(saved.status_code, 302)
        self.assertContains(Client().get(link, follow=True), "no longer works")
        self.assertEqual(guest.post(reverse("login"), {"username": "new@example.com", "password": chosen}).status_code, 302)
        self.assertContains(guest.get(reverse("portal")), "My profile")

    def test_cannot_be_used_to_take_over_an_account(self):
        before = self.worker.user.password
        self.login(self.hr)
        self.post("invite", self.worker.pk)  # Refused with a message, and no link.
        root = self.account("root", is_superuser=True)
        self.person("E6", root)
        self.post("invite", Employee.objects.get(employee_id="E6").pk)
        self.worker.user.refresh_from_db()
        self.assertEqual(self.worker.user.password, before)
        self.assertFalse(AuditLog.objects.filter(action="invited").exists())
        self.login(self.other.user)
        self.post("invite", self.worker.pk, expect=403)


@override_settings(MFA_REQUIRED=True)
class MFATests(HRTestCase):
    def enrol(self):
        self.client.get(reverse("mfa_setup"))
        device = TOTPDevice.objects.get(user=self.hr)
        return device, self.post("mfa_setup", code=f"{totp(device.bin_key):06d}", expect=200).context["codes"]

    def test_privileged_roles_must_enrol(self):
        self.login(self.hr)
        for path in ("/", "/records/payroll/", "/admin/", "/security/", "/password/change/"):
            self.assertRedirects(self.client.get(path), reverse("mfa_verify"), fetch_redirect_response=False)
        _, codes = self.enrol()
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.login(self.hr)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        self.assertRedirects(self.client.get(reverse("mfa_setup")), reverse("mfa_verify"))
        self.post("mfa_verify", code="000000", expect=200)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        StaticDevice.objects.get(user=self.hr).throttle_reset()  # Skip the pause after a wrong code.
        self.post("mfa_verify", code=codes[0])
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.login(self.hr)
        self.post("mfa_verify", code=codes[0], expect=200)  # Recovery codes work once.

    def test_guessing_is_throttled(self):
        self.login(self.hr)
        _, codes = self.enrol()
        self.login(self.hr)
        for _ in range(3):
            self.post("mfa_verify", code="zzzzzz", expect=200)
        self.post("mfa_verify", code=codes[1], expect=200)  # Correct, but too soon.

    def test_managers_must_enrol_but_employees_need_not(self):
        self.login(self.boss.user)
        self.assertEqual(self.client.get(reverse("portal")).status_code, 302)
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("portal")).status_code, 200)


class HeaderAndAuditTests(HRTestCase):
    def test_security_headers(self):
        self.login(self.hr)
        response = self.client.get(reverse("dashboard"))
        self.assertIn("default-src 'none'", response["Content-Security-Policy"])
        self.assertNotIn("unsafe", response["Content-Security-Policy"])
        for header, value in {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                              "Cache-Control": "no-store, private", "Referrer-Policy": "same-origin"}.items():
            self.assertEqual(response[header], value)

    def test_pages_have_no_inline_code(self):
        self.login(self.hr)
        for path in ("/", "/records/payroll/add/", "/records/leaves/", "/security/"):
            html = self.client.get(path).content.decode()
            self.assertNotRegex(html, r"<script(?![^>]*(src=|application/json))|\sstyle=|\son\w+=")

    def test_input_is_escaped(self):
        self.worker.first_name = "<script>alert(1)</script>"
        self.worker.save()
        self.login(self.hr)
        for path in ("/records/employees/", "/records/audit/", f"/employees/{self.worker.pk}/profile/"):
            self.assertNotContains(self.client.get(path), "<script>alert")

    def test_changes_are_audited_without_secrets(self):
        self.login(self.hr)
        self.post("pay_record", self.payroll().pk)
        entry = AuditLog.objects.filter(action="updated", object_type="payroll").first()
        self.assertEqual((entry.actor_name, entry.changes["paid"], entry.ip_address), ("hr", [False, True], "127.0.0.1"))
        self.worker.user.set_password("Another-Pass-77")
        self.worker.user.save()
        self.assertEqual(AuditLog.objects.filter(object_type="user").first().changes, {"password": ["***", "***"]})
        self.worker.user.groups.add(Group.objects.get(name="Auditor"))
        self.assertEqual(AuditLog.objects.first().action, "access_granted")

    def test_audit_log_is_append_only(self):
        entry = AuditLog.objects.first()
        for change in (entry.save, entry.delete, AuditLog.objects.all().delete, lambda: AuditLog.objects.update(action="x")):
            with self.assertRaises(PermissionError):
                change()

    def test_health(self):
        self.assertEqual(self.client.get("/healthz/").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/readyz/").json(), {"status": "ok"})


class UpgradeTests(TransactionTestCase):
    def test_existing_staff_become_hr_admins(self):
        from django.db import connection
        User = get_user_model()
        staff = User.objects.create_user("old-hr", is_staff=True)
        root = User.objects.create_superuser("root")
        with connection.schema_editor() as editor:
            import_module("core.migrations.0003_existing_accounts").forwards(apps, editor)
        self.assertEqual([g.name for g in staff.groups.all()], ["HR Admin"])
        self.assertFalse(root.groups.exists())
