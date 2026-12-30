"""Self-serve workspace signup: create an Organization, its owner account, and
the Membership that ties them together, then sign the owner in."""
from django.contrib.auth import get_user_model, login
from django.contrib.auth.models import Group
from django.db import transaction
from django.shortcuts import redirect, render

from .. import audit, tenancy
from ..forms import SignupForm
from ..models import Membership, Organization
from ..roles import HR_ADMIN


@transaction.atomic
def _provision(data):
    org = Organization.objects.create(name=data["company_name"], slug=data["slug"])
    User = get_user_model()
    owner = User.objects.create_user(username=data["email"], email=data["email"],
                                     password=data["password1"],
                                     first_name=data["full_name"][:150], is_staff=True)
    admin_group = Group.objects.filter(name=HR_ADMIN).first()
    if admin_group:
        owner.groups.add(admin_group)
    Membership.objects.create(user=owner, organization=org, is_owner=True)
    with tenancy.use_organization(org):
        audit.record("created", org, actor=owner)
    return org, owner


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        _org, owner = _provision(form.cleaned_data)
        login(request, owner, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("dashboard")
    return render(request, "core/signup.html", {"form": form})
