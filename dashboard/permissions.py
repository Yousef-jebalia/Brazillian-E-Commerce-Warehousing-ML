from functools import wraps

from django.core.exceptions import PermissionDenied
from django.contrib.auth.views import redirect_to_login

from .models import User


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not request.user.is_superuser and request.user.role not in (*roles, User.Role.OWNER):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator
