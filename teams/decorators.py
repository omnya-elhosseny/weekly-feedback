from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from teams.models import Membership


def active_admin_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapped_view(request, *args, **kwargs):
        try:
            membership = request.user.team_membership
        except Membership.DoesNotExist:
            raise PermissionDenied

        if not membership.is_active or membership.role != Membership.Role.ADMIN:
            raise PermissionDenied

        return view_func(request, *args, **kwargs)

    return wrapped_view
