import base64
import hashlib
import hmac
import json
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .auth import create_token, error, request_token, token_required
from .models import AuthToken, PasswordReset, Report, User
from .utils import (
    clean_hashtags,
    clean_text,
    client_ip,
    esc_html,
    expire_if_needed,
    me_dto,
    notify_user,
    rate_ok,
    touch,
)

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHOTO_URL_RE = re.compile(r"^https?://.{8,300}$")
PHOTO_DATA_RE = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


def parse_body(request):
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def method_not_allowed():
    return error("Method not allowed.", status=405)


@csrf_exempt
def register_view(request):
    if request.method != "POST":
        return method_not_allowed()
    if not rate_ok("reg:" + client_ip(request), 5, 60):
        return error("Too many attempts. Please wait a minute.")
    body = parse_body(request)
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    name = clean_text(body.get("name"), 40)
    gender = "male" if body.get("gender") == "male" else "female"
    try:
        age = int(body.get("age"))
    except (TypeError, ValueError):
        age = 0
    if not EMAIL_RE.match(email):
        return error("Please enter a valid email address.")
    if len(password) < 6:
        return error("Password must be 6+ characters.")
    if len(name) < 2:
        return error("Please enter your name.")
    if not (18 <= age <= 99):
        return error("You must be an adult.")
    if User.objects.count() >= getattr(settings, "MAX_USERS", 5000):
        return error("Registrations are temporarily full. Please try again later.")
    if User.objects.filter(email=email).exists():
        return error("An account with this email already exists. Try logging in.")
    user = User.objects.create_user(
        email=email,
        name=name,
        password=password,
        gender=gender,
        age=age,
        country=str(body.get("country") or "US").strip().upper()[:2] or "US",
        language=str(body.get("language") or "en").strip()[:8] or "en",
        city=clean_text(body.get("city"), 40),
        job=clean_text(body.get("job"), 60),
        bio=str(body.get("bio") or "")[:300],
        hashtags=clean_hashtags(body.get("hashtags")),
    )
    token = create_token(user)
    notify_user(
        user,
        "👋",
        "Welcome to GlobalMatch, <strong>" + esc_html(user.name) + "</strong>!",
        "dashboard" if gender == "female" else "package",
    )
    return JsonResponse({"token": token, "me": me_dto(user)})


@csrf_exempt
def login_view(request):
    if request.method != "POST":
        return method_not_allowed()
    if not rate_ok("login:" + client_ip(request), 10, 60):
        return error("Too many attempts. Please wait a minute.")
    body = parse_body(request)
    email = str(body.get("email") or "").strip().lower()
    user = User.objects.filter(email=email).first()
    if not user or not user.check_password(str(body.get("password") or "")):
        return error("Invalid email or password.", status=401)
    if user.suspended:
        return error("This account has been suspended. Contact support@globalmatch.com.")
    token = create_token(user)
    touch(user)
    expire_if_needed(user)
    return JsonResponse({"token": token, "me": me_dto(user)})


@csrf_exempt
def logout_view(request):
    if request.method != "POST":
        return method_not_allowed()
    body = parse_body(request)
    token = request_token(request, body)
    if token:
        AuthToken.objects.filter(key_hash=hashlib.sha256(token.encode("utf-8")).hexdigest()).delete()
    return JsonResponse({"ok": True})


@csrf_exempt
@token_required
def me_view(request):
    if request.method not in ("GET", "PATCH", "DELETE"):
        return method_not_allowed()
    user = request.user_obj
    if request.method == "GET":
        return JsonResponse({"me": me_dto(user)})
    if request.method == "DELETE":
        # Remove this user's id from everyone else's block lists.
        for other in User.objects.exclude(id=user.id):
            blocks = other.blocks or []
            if str(user.id) in blocks:
                other.blocks = [b for b in blocks if b != str(user.id)]
                other.save(update_fields=["blocks"])
        Report.objects.filter(reported=user).delete()
        user.delete()
        return JsonResponse({"ok": True})
    body = parse_body(request)
    if "name" in body:
        name = clean_text(body.get("name"), 40)
        if len(name) < 2:
            return error("Please enter your name.")
        user.name = name
    if "age" in body:
        try:
            age = int(body.get("age"))
        except (TypeError, ValueError):
            return error("You must be an adult.")
        if not (18 <= age <= 99):
            return error("You must be an adult.")
        user.age = age
    if "country" in body:
        user.country = str(body.get("country") or "").strip().upper()[:2]
    if "language" in body:
        user.language = str(body.get("language") or "").strip()[:8]
    if "city" in body:
        user.city = clean_text(body.get("city"), 40)
    if "job" in body:
        user.job = clean_text(body.get("job"), 60)
    if "bio" in body:
        user.bio = str(body.get("bio") or "")[:300]
    if "hashtags" in body:
        user.hashtags = clean_hashtags(body.get("hashtags"))
    prefs_in = body.get("prefs")
    if isinstance(prefs_in, dict):
        prefs = dict(user.prefs or {})
        for key in ("notifLikes", "notifMsgs", "notifMatches", "notifPkg", "hidePhotos", "showOnline"):
            if key in prefs_in:
                prefs[key] = bool(prefs_in[key])
        if "profileVisibility" in prefs_in:
            visibility = str(prefs_in.get("profileVisibility") or "")
            if visibility in ("Everyone", "Only people I like", "Nobody (pause my profile)"):
                prefs["profileVisibility"] = visibility
        user.prefs = prefs
    touch(user)
    user.save()
    return JsonResponse({"me": me_dto(user)})


@csrf_exempt
@token_required
def set_photos_view(request):
    if request.method != "POST":
        return method_not_allowed()
    body = parse_body(request)
    photos = body.get("photos")
    if not isinstance(photos, list):
        return error("Invalid photos.")
    urls = []
    for item in photos:
        value = str(item or "")
        if PHOTO_URL_RE.match(value):
            urls.append(value[:320])
        elif len(value) <= 700000 and PHOTO_DATA_RE.match(value):
            urls.append(value)
        if len(urls) >= 6:
            break
    request.user_obj.photos = urls
    request.user_obj.save(update_fields=["photos"])
    return JsonResponse({"me": me_dto(request.user_obj)})


@csrf_exempt
@token_required
def upload_photo_view(request):
    if request.method != "POST":
        return method_not_allowed()
    upload = request.FILES.get("photo")
    if not upload:
        return error("No photo file received.")
    if upload.size > 5 * 1024 * 1024:
        return error("Photo is too large (max 5 MB).")
    content_type = (upload.content_type or "image/jpeg").split(";")[0].strip()
    if not content_type.startswith("image/"):
        return error("Please choose an image file.")
    encoded = base64.b64encode(upload.read()).decode("ascii")
    return JsonResponse({"url": "data:" + content_type + ";base64," + encoded})


@csrf_exempt
@token_required
def change_password_view(request):
    if request.method != "POST":
        return method_not_allowed()
    body = parse_body(request)
    user = request.user_obj
    if not user.check_password(str(body.get("cur") or "")):
        return error("Current password is incorrect.")
    new_pass = str(body.get("newPass") or "")
    if len(new_pass) < 6:
        return error("New password must be 6+ characters.")
    user.set_password(new_pass)
    user.save(update_fields=["password"])
    return JsonResponse({"ok": True})


@csrf_exempt
@token_required
def delete_account_view(request):
    if request.method != "DELETE":
        return method_not_allowed()
    user = request.user_obj
    # Remove this user's id from everyone else's block lists.
    for other in User.objects.exclude(id=user.id):
        blocks = other.blocks or []
        if str(user.id) in blocks:
            other.blocks = [b for b in blocks if b != str(user.id)]
            other.save(update_fields=["blocks"])
    Report.objects.filter(reported=user).delete()
    user.delete()
    return JsonResponse({"ok": True})


@csrf_exempt
def forgot_view(request):
    if request.method != "POST":
        return method_not_allowed()
    if not rate_ok("forgot:" + client_ip(request), 6, 60):
        return error("Too many attempts. Please wait a minute.")
    body = parse_body(request)
    email = str(body.get("email") or "").strip().lower()
    if not User.objects.filter(email=email).exists():
        return JsonResponse({"sent": True, "devCode": None})
    code = str(100000 + secrets.randbelow(900000))
    code_hash = hashlib.sha256((code + ":" + email).encode("utf-8")).hexdigest()
    PasswordReset.objects.update_or_create(
        email=email,
        defaults={"code_hash": code_hash, "expires_at": timezone.now() + timedelta(minutes=15), "attempts": 0},
    )
    return JsonResponse({"sent": True, "devCode": code if getattr(settings, "RESET_ECHO", False) else None})


@csrf_exempt
def reset_view(request):
    if request.method != "POST":
        return method_not_allowed()
    body = parse_body(request)
    email = str(body.get("email") or "").strip().lower()
    code = str(body.get("code") or "").strip()
    new_pass = str(body.get("newPass") or "")
    rec = PasswordReset.objects.filter(email=email).order_by("-created_at").first()
    if not rec or timezone.now() > rec.expires_at:
        return error("This code has expired. Request a new reset code.")
    rec.attempts += 1
    rec.save(update_fields=["attempts"])
    if rec.attempts > 5:
        PasswordReset.objects.filter(email=email).delete()
        return error("Too many attempts. Request a new reset code.")
    candidate = hashlib.sha256((code + ":" + email).encode("utf-8")).hexdigest()
    if not hmac.compare_digest(candidate, rec.code_hash):
        return error("Invalid code.")
    if len(new_pass) < 6:
        return error("New password must be 6+ characters.")
    user = User.objects.filter(email=email).first()
    if not user:
        return error("Account not found.")
    user.set_password(new_pass)
    user.save(update_fields=["password"])
    PasswordReset.objects.filter(email=email).delete()
    AuthToken.objects.filter(user=user).delete()
    return JsonResponse({"ok": True})
