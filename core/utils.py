import html as _html
import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import Like, Notification, Package, User

_BAD_CHARS = "<>&" + chr(34) + chr(39)


def ms(dt):
    """Datetime -> milliseconds since epoch (0 when unset), matching the JS API."""
    if not dt:
        return 0
    return int(dt.timestamp() * 1000)


def esc_html(value):
    return _html.escape(str(value if value is not None else ""), quote=True)


def clean_text(value, maxlen):
    cleaned = str(value or "")
    for ch in _BAD_CHARS:
        cleaned = cleaned.replace(ch, "")
    return cleaned.strip()[:maxlen]


def clean_hashtags(value):
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        tag = str(item or "").lstrip("#").lower()
        tag = re.sub(r"\s+", "-", tag)
        tag = re.sub(r"[^a-z0-9-]", "", tag)[:30]
        if tag and tag not in out and len(out) < 10:
            out.append(tag)
    return out


def touch(user):
    user.last_active_at = timezone.now()
    user.save(update_fields=["last_active_at"])


def pkg_name(code):
    return {"bronze": "Starter", "silver": "Standard", "gold": "Premium", "Elite": "Elite", "platinum": "Elite"}.get(code, code or "")


def can_see_likers(user):
    return bool(user) and (user.gender == "female" or (user.package_id in ("gold", "platinum")))


def blocked_between(a, b):
    if not a or not b:
        return False
    return str(b.id) in (a.blocks or []) or str(a.id) in (b.blocks or [])


def liked_by(from_id, to_id):
    return Like.objects.filter(from_user_id=from_id, to_user_id=to_id).exists()


def is_match(a_id, b_id):
    return liked_by(a_id, b_id) and liked_by(b_id, a_id)


def notify_user(user, icon, html_text, goto=""):
    notif = Notification.objects.create(user=user, icon=icon or "", html=html_text, goto=goto or "", unread=True)
    keep_ids = list(
        Notification.objects.filter(user=user).order_by("-created_at").values_list("id", flat=True)[:100]
    )
    Notification.objects.filter(user=user).exclude(id__in=keep_ids).delete()
    return notif


def expire_if_needed(user):
    """Expire/renew-remind a package in place. Returns True when changed."""
    if not user or not user.package_id:
        return False
    now = timezone.now()
    changed = False
    if user.pkg_expires_at and now > user.pkg_expires_at:
        user.package = None
        user.likes_left = 0
        user.messages_left = 0
        user.pkg_expires_at = None
        user.pkg_reminded_for = None
        user.save(update_fields=["package", "likes_left", "messages_left", "pkg_expires_at", "pkg_reminded_for"])
        notify_user(user, "📦", "Your package has expired. Choose a new package to keep going.", "package")
        changed = True
    elif user.pkg_expires_at and not user.suspended:
        left = user.pkg_expires_at - now
        if timedelta(0) < left < timedelta(days=3) and user.pkg_reminded_for != user.pkg_expires_at:
            user.pkg_reminded_for = user.pkg_expires_at
            user.save(update_fields=["pkg_reminded_for"])
            notify_user(
                user,
                "📦",
                "Your <strong>" + esc_html(pkg_name(user.package_id)) + "</strong> package ends soon. Renew or upgrade in My Package.",
                "package",
            )
            changed = True
    return changed


def profile_dto(user):
    recent = bool(user.last_active_at and (timezone.now() - user.last_active_at) < timedelta(minutes=5))
    prefs = user.prefs or {}
    return {
        "id": str(user.id),
        "name": user.name,
        "age": user.age,
        "country": user.country,
        "language": user.language or "en",
        "city": user.city or "",
        "job": user.job or "",
        "bio": user.bio or "",
        "hashtags": user.hashtags or [],
        "photos": list(user.photos or []),
        "verified": bool(user.verified),
        "featured": bool(user.featured),
        "online": bool(not user.suspended and recent and prefs.get("showOnline") is not False),
    }


def likers_count_for(user):
    count = 0
    for like in Like.objects.filter(to_user=user).select_related("from_user"):
        other = like.from_user
        if other.suspended or blocked_between(other, user):
            continue
        if is_match(other.id, user.id):
            continue
        count += 1
    return count


def me_dto(user):
    payments = [
        {
            "date": ms(p.created_at),
            "pkg": p.pkg,
            "local": float(p.local),
            "bucket": p.bucket,
            "usd": float(p.usd),
            "status": p.status,
        }
        for p in user.payments.all()[:10]
    ]
    blocked = []
    for bid in user.blocks or []:
        other = User.objects.filter(id=bid).first()
        if other:
            blocked.append({"id": str(other.id), "name": other.name})
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "gender": user.gender,
        "age": user.age,
        "country": user.country,
        "language": user.language or "en",
        "city": user.city or "",
        "job": user.job or "",
        "bio": user.bio or "",
        "hashtags": user.hashtags or [],
        "photos": list(user.photos or []),
        "verified": bool(user.verified),
        "featured": bool(user.featured),
        "isAdmin": bool(user.is_staff),
        "suspended": bool(user.suspended),
        "packageCode": user.package_id or None,
        "likesLeft": user.likes_left or 0,
        "messagesLeft": user.messages_left or 0,
        "pkgExpiresAt": ms(user.pkg_expires_at),
        "likedIds": [str(x) for x in user.likes_sent.values_list("to_user_id", flat=True)],
        "passedIds": [str(x) for x in user.passes_sent.values_list("to_user_id", flat=True)],
        "canSeeLikers": can_see_likers(user),
        "likersCount": likers_count_for(user),
        "notifUnread": Notification.objects.filter(user=user, unread=True).count(),
        "prefs": user.prefs or {},
        "blocked": blocked,
        "payments": payments,
        "createdAt": ms(user.created_at),
    }


def settings_dto():
    return {
        p.code: {"usd": float(p.usd), "likes": p.likes, "messages": p.messages}
        for p in Package.objects.all()
    }


def package_dto(pkg):
    return {"code": pkg.code, "name": pkg.name, "usd": float(pkg.usd), "likes": pkg.likes, "messages": pkg.messages}


_rate_buckets = {}


def rate_ok(key, limit, window_seconds=60):
    now_ts = timezone.now().timestamp()
    bucket = _rate_buckets.setdefault(key, [])
    bucket[:] = [t for t in bucket if now_ts - t < window_seconds]
    if len(bucket) >= limit:
        return False
    bucket.append(now_ts)
    return True


def client_ip(request):
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")
