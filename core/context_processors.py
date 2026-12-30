from .models import Notification
from .policies import can_manage_billing, has_team, profile_for


def navigation(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    unread = Notification.objects.filter(recipient=user, read_at__isnull=True)
    return {
        "nav_profile": profile_for(user),
        "nav_team": has_team(user),
        "nav_hr": user.has_perm("core.view_employee"),
        "nav_billing": can_manage_billing(user),
        "notif_unread": unread.count(),
        "notif_recent": list(unread[:6]),
    }
