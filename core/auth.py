import hashlib
import secrets
from functools import wraps

from django.http import JsonResponse

from .models import AuthToken, User
from .utils import expire_if_needed, touch


def hash_token(token):
    return hashlib.sha256(str(token or "").encode("utf-8")).hexdigest()


def create_token(user):
    token = secrets.token_hex(32)
    AuthToken.objects.create(key_hash=hash_token(token), user=user)
    return token


def user_from_token(token):
    if not token:
        return None
    row = AuthToken.objects.select_related("user").filter(key_hash=hash_token(token)).first()
    if not row or not row.user.is_active:
        return None
    return row.user


def request_token(request, body=None):
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    session_header = request.headers.get("X-Session-Token", "")
    if session_header:
        return session_header.strip()
    if isinstance(body, dict) and body.get("token"):
        return str(body["token"])
    return ""


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def token_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        user = user_from_token(request_token(request))
        if not user:
            return error("Please log in again.", status=401)
        request.user_obj = user
        try:
            expire_if_needed(user)
        except Exception:
            pass
        try:
            touch(user)
        except Exception:
            pass
        return view(request, *args, **kwargs)

    return wrapped


def admin_required(view):
    @token_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not getattr(request, "user_obj", None) or not request.user_obj.is_staff:
            return error("Admins only.", status=403)
        return view(request, *args, **kwargs)

    return wrapped
