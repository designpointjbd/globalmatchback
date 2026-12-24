from datetime import timedelta

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .auth import error, request_token, token_required, user_from_token
from .models import AuthToken, Like, Message, Notification, Package, Pass, PasswordReset, Payment, Report, User
from .utils import (
    blocked_between,
    can_see_likers,
    client_ip,
    esc_html,
    expire_if_needed,
    likers_count_for,
    me_dto,
    ms,
    notify_user,
    package_dto,
    pkg_name,
    profile_dto,
    settings_dto,
)

PKG_IDS = ["bronze", "silver", "gold", "platinum"]
DEFAULT_PACKAGES = [
    ("bronze", "Starter", "19.99", 25, 20, 1),
    ("silver", "Standard", "39.99", 100, 75, 2),
    ("gold", "Premium", "79.99", 300, 250, 3),
    ("platinum", "Elite", "149.99", 9999, 9999, 4),
]


def ensure_packages_seeded():
    for code, name, usd, likes, messages, sort in DEFAULT_PACKAGES:
        Package.objects.get_or_create(
            code=code,
            defaults={"name": name, "usd": usd, "likes": likes, "messages": messages, "sort": sort},
        )


def _now_api_base():
    return (os.environ.get("NOW_API_BASE") or "https://api.nowpayments.io/v1").rstrip("/")


def _frontend_base():
    return (os.environ.get("FRONTEND_BASE_URL") or "https://seekbride.com").rstrip("/")


def _activate_package(user, plan):
    """Grant/refresh a purchased package (called after confirmed payment)."""
    now = timezone.now()
    remaining_likes = 0
    remaining_messages = 0
    if user.package_id:
        old_expiry = user.pkg_expires_at or now
        old_plan = user.package
        if old_plan:
            days_remaining = max(0, (old_expiry - now).days)
            if days_remaining > 0:
                remaining_likes = int(old_plan.likes * days_remaining / 30)
                remaining_messages = int(old_plan.messages * days_remaining / 30)
    user.package = plan
    user.likes_left = plan.likes + remaining_likes
    user.messages_left = plan.messages + remaining_messages
    user.pkg_expires_at = now + timedelta(days=30)
    user.pkg_reminded_for = None
    user.save(update_fields=["package", "likes_left", "messages_left", "pkg_expires_at", "pkg_reminded_for"])
    if (user.prefs or {}).get("notifPkg") is not False:
        notify_user(user, "📦", "Your <strong>" + esc_html(pkg_name(plan.code)) + "</strong> package is active for 30 days.", "dashboard")


@csrf_exempt
def health_view(request):
    return JsonResponse({"ok": True, "service": "globalmatch-api"})


@csrf_exempt
def settings_view(request):
    ensure_packages_seeded()
    return JsonResponse({"settings": settings_dto()})


@csrf_exempt
def packages_view(request):
    ensure_packages_seeded()
    return JsonResponse({"packages": [package_dto(p) for p in Package.objects.all()]})


@csrf_exempt
@token_required
def purchase_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    import json

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}
    user = request.user_obj
    if user.is_staff:
        return error("Admin accounts have no package.")
    if user.gender != "male":
        return error("Women are always free — no package needed.")
    if user.suspended:
        return error("Account suspended.")
    pkg_id = str(body.get("pkgId") or "")
    try:
        plan = Package.objects.get(code=pkg_id)
    except Package.DoesNotExist:
        return error("Unknown package.")
    if pkg_id not in PKG_IDS:
        return error("Unknown package.")
    try:
        local_amount = float(body.get("localAmount"))
    except (TypeError, ValueError):
        local_amount = float(plan.usd)

    # Real checkout via NOWPayments: create a Pending payment + invoice,
    # redirect the buyer to pay, and let the IPN callback (below) activate
    # the package only after the payment actually finishes. Keys come from
    # the environment (NOW_API_KEY / NOW_IPN_KEY) - never hardcode them.
    api_key = os.environ.get("NOW_API_KEY") or ""
    if not api_key:
        return error("Payments are not available yet. Please try again later.", status=503)
    payment = Payment.objects.create(
        user=user,
        pkg=pkg_id,
        usd=plan.usd,
        local=local_amount,
        bucket=str(body.get("bucket") or "USD")[:4] or "USD",
        status="Pending",
        demo=False,
        provider="nowpayments",
    )
    payload = {
        "price_amount": float(plan.usd),
        "price_currency": "usd",
        "order_id": str(payment.id),
        "order_description": "GlobalMatch %s package" % plan.name,
        "ipn_callback_url": request.build_absolute_uri("/api/packages/nowpayments-ipn/"),
        "success_url": _frontend_base() + "/?np_paid=1",
        "cancel_url": _frontend_base() + "/?np_cancel=1",
    }
    try:
        req = urllib.request.Request(
            _now_api_base() + "/invoice",
            data=json.dumps(payload).encode("utf-8"),
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            inv = json.loads(resp.read().decode("utf-8") or "{}")
    except Exception:
        payment.delete()
        return error("Payment provider is unavailable. Please try again in a minute.", status=502)
    invoice_url = inv.get("invoice_url") or ""
    if not invoice_url:
        payment.delete()
        return error("Could not start checkout. Please try again.", status=502)
    payment.provider_ref = str(inv.get("id") or "")[:64]
    payment.save(update_fields=["provider_ref"])
    return JsonResponse({"invoice_url": invoice_url, "payment_id": str(payment.id)})


def _now_sig_valid(payload, sig, secret):
    """Verify NOWPayments IPN signature (HMAC-SHA512 of sorted-key JSON)."""
    if not sig or not secret or not isinstance(payload, dict):
        return False
    sig = sig.strip().lower()
    bodies = []
    try:
        bodies.append(json.dumps(payload, sort_keys=True).encode("utf-8"))
    except Exception:
        pass
    try:
        bodies.append(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    except Exception:
        pass
    try:
        # NOWPayments signs from PHP json_encode, which escapes slashes.
        bodies.append(json.dumps(payload, sort_keys=True, separators=(",", ":")).replace("/", "\\/").encode("utf-8"))
    except Exception:
        pass
    for body in bodies:
        expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha512).hexdigest()
        if hmac.compare_digest(expected, sig):
            return True
    return False


@csrf_exempt
def nowpayments_ipn_view(request):
    """NOWPayments IPN callback: confirm payment, then activate package."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return JsonResponse({"error": "Invalid JSON."}, status=400)
    secret = os.environ.get("NOW_IPN_KEY") or ""
    sig = request.headers.get("x-nowpayments-sig") or ""
    if not _now_sig_valid(payload, sig, secret):
        return JsonResponse({"error": "Bad signature."}, status=401)
    order_id = str(payload.get("order_id") or "")
    payment_ref = str(payload.get("payment_id") or "")
    payment = None
    if order_id:
        try:
            payment = Payment.objects.get(id=order_id)
        except (Payment.DoesNotExist, ValueError):
            payment = None
    if payment is None and payment_ref:
        payment = Payment.objects.filter(provider_ref=payment_ref).first()
    if payment is None:
        return JsonResponse({"error": "Unknown order."}, status=404)
    if payment.status == "Paid":
        return JsonResponse({"ok": True})
    status = str(payload.get("payment_status") or "")
    if status == "finished":
        try:
            plan = Package.objects.get(code=payment.pkg)
        except Package.DoesNotExist:
            return JsonResponse({"error": "Unknown package."}, status=400)
        payment.status = "Paid"
        payment.demo = False
        if payment_ref:
            payment.provider_ref = payment_ref[:64]
        payment.save(update_fields=["status", "demo", "provider_ref"])
        _activate_package(payment.user, plan)
        return JsonResponse({"ok": True})
    if status == "refunded":
        payment.status = "Refunded"
        payment.save(update_fields=["status"])
    # failed/expired/partially_paid/waiting: leave Pending (a fresh
    # purchase attempt creates a new invoice); NOWPayments may retry.
    return JsonResponse({"ok": True})


@csrf_exempt
@token_required
def dashboard_view(request):
    user = request.user_obj
    opposite = "male" if user.gender == "female" else "female"
    featured = []
    for other in User.objects.filter(featured=True, suspended=False, gender=opposite).exclude(id=user.id)[:50]:
        if blocked_between(user, other):
            continue
        featured.append(profile_dto(other))
        if len(featured) >= 12:
            break
    featured.sort(key=lambda p: 0 if p["online"] else 1)
    stats = {
        "matches": user.likes_sent.count() and sum(1 for lid in user.likes_sent.values_list("to_user_id", flat=True) if Like.objects.filter(from_user_id=lid, to_user_id=user.id).exists()),
        "likesReceived": likers_count_for(user),
        "likesLeft": user.likes_left or 0,
        "messagesLeft": user.messages_left or 0,
        "unreadNotifications": Notification.objects.filter(user=user, unread=True).count(),
    }
    return JsonResponse({"me": me_dto(user), "stats": stats, "featured": featured})


def _dev_enabled():
    return bool(getattr(settings, "DEV_TOOLS_ENABLED", False))


@csrf_exempt
def dev_info_view(request):
    user = user_from_token(request_token(request))
    return JsonResponse({"isDev": bool(_dev_enabled() and user and user.is_staff)})


@csrf_exempt
@token_required
def dev_promote_view(request):
    if not _dev_enabled():
        return error("Developer tools are only available to the generator owner.", status=403)
    user = request.user_obj
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    return JsonResponse({"me": me_dto(user)})


@csrf_exempt
@token_required
def dev_wipe_view(request):
    if not (_dev_enabled() and request.user_obj.is_superuser):
        return error("Developer tools are only available to the generator owner.", status=403)
    Report.objects.all().delete()
    Message.objects.all().delete()
    Notification.objects.all().delete()
    Like.objects.all().delete()
    Pass.objects.all().delete()
    Payment.objects.all().delete()
    AuthToken.objects.all().delete()
    PasswordReset.objects.all().delete()
    User.objects.all().delete()
    ensure_packages_seeded()
    return JsonResponse({"ok": True})


@csrf_exempt
def cron_expire_view(request):
    secret = getattr(settings, "CRON_SECRET", "")
    provided = request.headers.get("Authorization", "")
    if not secret or provided != "Bearer " + secret:
        return error("Forbidden.", status=403)
    changed = 0
    for user in User.objects.filter(package__isnull=False):
        try:
            if expire_if_needed(user):
                changed += 1
        except Exception:
            continue
    return JsonResponse({"expired": changed})
