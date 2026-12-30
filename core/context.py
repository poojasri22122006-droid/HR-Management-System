"""The current request, for code (audit, logging) that is not handed one."""
from contextvars import ContextVar

_request = ContextVar("request", default=None)


def set_request(request):
    return _request.set(request)


def reset_request(token):
    _request.reset(token)


def current_request():
    return _request.get()


def current_user():
    user = getattr(current_request(), "user", None)
    return user if user is not None and user.is_authenticated else None


def client_ip():
    request = current_request()
    return request.META.get("REMOTE_ADDR") or None if request else None


def request_id():
    return getattr(current_request(), "request_id", "")
