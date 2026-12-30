"""Carry existing accounts over to role-based access.

Before this release every staff account had full HR access, so staff become HR
Admins and lose nothing. Leavers' logins are closed, as they now are on exit.
The role's permissions are attached after migrating, by core.roles.sync_roles.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    db = schema_editor.connection.alias
    User = apps.get_model("auth", "User")
    Group = apps.get_model("auth", "Group")
    staff = User.objects.using(db).filter(is_staff=True, is_superuser=False)
    if staff.exists():
        group, _ = Group.objects.using(db).get_or_create(name="HR Admin")
        group.user_set.add(*staff)
    User.objects.using(db).filter(employee_profile__status="inactive", is_staff=False,
                                  is_superuser=False).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("core", "0002_enterprise_hardening"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
