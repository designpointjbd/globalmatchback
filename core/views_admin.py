import json
import math
from datetime import timedelta
from decimal import Decimal

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .auth import admin_required, error
from .models import Package, Payment, Report, User
from .utils import ms, notify_user, pkg_name, settings_dto
from .views_misc import DEFAULT_PACKAGES, PKG_IDS


def parse_body(request):
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


@csrf_exempt
@admin_required
def admin_dashboard_view(request):
    if request.method != "GET":
        return error("Method not allowed.", status=405)
    users = list(User.objects.all())
    women = sum(1 for u in users if u.gender == "female")
    paying_men = sum(1 for u in users if u.gender == "male" and u.package_id)
    revenue = sum((float(p.usd) for p in Payment.objects.filter(status="Paid")), 0.0)
    now = timezone.now()
    open_reports = Report.objects.filter(status__in=["Open", "Escalated"])
    expiring_soon = sum(
        1
        for u in users
        if u.package_id and u.pkg_expires_at and now < u.pkg_expires_at < now + timedelta(days=7)
    )
    payments = []
    for p in Payment.objects.all()[:200]:
        member = p.user
        payments.append({
            "id": str(p.id),
            "date": ms(p.created_at),
            "member": member.name if member else "Deleted user",
            "country": member.country if member else "US",
            "pkg": pkg_name(p.pkg),
            "local": float(p.local),
            "bucket": p.bucket,
            "usd": float(p.usd),
            "status": p.status,
        })
    users_out = []
    for u in users[:500]:
        if u.is_staff:
            user_type, pkg_label = "Staff", "Staff"
        elif u.gender == "female":
            user_type, pkg_label = "Female", "Free Forever"
        else:
            user_type = "Male"
            pkg_label = pkg_name(u.package_id) if u.package_id else "None yet"
        if u.suspended:
            status = "Suspended"
        elif u.gender == "male" and not u.package_id and not u.is_staff:
            status = "Pending payment"
        else:
            status = "Active"
        users_out.append({
            "id": str(u.id),
            "name": u.name,
            "email": u.email,
            "type": user_type,
            "country": u.country,
            "pkg": pkg_label,
            "status": status,
            "verified": bool(u.verified),
            "featured": bool(u.featured),
        })
    disputes = []
    for r in open_reports:
        disputes.append({
            "id": str(r.id),
            "when": ms(r.created_at),
            "kind": r.kind,
            "from": r.reporter.name if r.reporter else "Deleted user",
            "target": r.reported.name if r.reported else "—",
            "reason": r.reason,
            "detail": r.detail,
            "status": r.status,
            "escalated": r.status == "Escalated",
        })
    return JsonResponse({
        "stats": {
            "totalUsers": len(users),
            "women": women,
            "payingMen": paying_men,
            "revenueUsd": round(revenue * 100) / 100,
            "openDisputes": open_reports.count(),
            "expiringSoon": expiring_soon,
        },
        "payments": payments,
        "users": users_out,
        "disputes": disputes,
    })


@csrf_exempt
@admin_required
def admin_refund_view(request, payment_id):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    payment = Payment.objects.filter(id=payment_id).first()
    if not payment:
        return error("Payment not found.")
    payment.status = "Refunded"
    payment.save(update_fields=["status"])
    user = payment.user
    if user and user.package_id == payment.pkg:
        user.package = None
        user.likes_left = 0
        user.messages_left = 0
        user.pkg_expires_at = None
        user.save(update_fields=["package", "likes_left", "messages_left", "pkg_expires_at"])
        notify_user(user, "📦", "Your package payment was refunded and the package cancelled.", "package")
    return JsonResponse({"ok": True})


@csrf_exempt
@admin_required
def admin_mark_paid_view(request, payment_id):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    payment = Payment.objects.filter(id=payment_id).first()
    if not payment:
        return error("Payment not found.")
    payment.status = "Paid"
    payment.save(update_fields=["status"])
    user = payment.user
    plan = Package.objects.filter(code=payment.pkg).first()
    if user and plan and user.gender == "male":
        user.package = plan
        user.likes_left = plan.likes
        user.messages_left = plan.messages
        user.pkg_expires_at = timezone.now() + timedelta(days=30)
        user.pkg_reminded_for = None
        user.save(update_fields=["package", "likes_left", "messages_left", "pkg_expires_at", "pkg_reminded_for"])
    return JsonResponse({"ok": True})


@csrf_exempt
@admin_required
def admin_set_user_view(request, user_id):
    if request.method != "PATCH":
        return error("Method not allowed.", status=405)
    admin = request.user_obj
    user = User.objects.filter(id=user_id).first()
    if not user:
        return error("User not found.")
    body = parse_body(request)
    field = str(body.get("field") or "")
    value = bool(body.get("value"))
    if field == "verified":
        user.verified = value
    elif field == "featured":
        user.featured = value
    elif field == "suspended":
        if user.id == admin.id:
            return error("You cannot suspend your own admin account.")
        user.suspended = value
    else:
        return error("Unknown field.")
    user.save(update_fields=[field])
    return JsonResponse({"ok": True})


@csrf_exempt
@admin_required
def admin_dispute_act_view(request, report_id):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    report = Report.objects.filter(id=report_id).first()
    if not report:
        return error("Item not found.")
    act = str(parse_body(request).get("act") or "")
    mapping = {"resolve": "Resolved", "dismiss": "Dismissed", "escalate": "Escalated"}
    if act not in mapping:
        return error("Unknown action.")
    report.status = mapping[act]
    report.save(update_fields=["status"])
    return JsonResponse({"ok": True})


@csrf_exempt
@admin_required
def admin_packages_view(request):
    if request.method != "PATCH":
        return error("Method not allowed.", status=405)
    incoming = parse_body(request).get("settings") or {}
    defaults = {row[0]: row for row in DEFAULT_PACKAGES}
    for code in PKG_IDS:
        defaults_row = defaults.get(code)
        plan, _created = Package.objects.get_or_create(
            code=code,
            defaults={
                "name": defaults_row[1] if defaults_row else code,
                "usd": defaults_row[2] if defaults_row else "0",
                "likes": defaults_row[3] if defaults_row else 0,
                "messages": defaults_row[4] if defaults_row else 0,
                "sort": defaults_row[5] if defaults_row else 0,
            },
        )
        spec = incoming.get(code) if isinstance(incoming, dict) else None
        spec = spec if isinstance(spec, dict) else {}
        try:
            usd = float(spec.get("usd"))
            if not math.isfinite(usd) or usd < 0 or usd > 10000:
                usd = float(plan.usd)
        except (TypeError, ValueError):
            usd = float(plan.usd)
        try:
            likes = int(spec.get("likes"))
            if not (1 <= likes <= 9999):
                likes = plan.likes
        except (TypeError, ValueError):
            likes = plan.likes
        try:
            messages = int(spec.get("messages"))
            if not (1 <= messages <= 9999):
                messages = plan.messages
        except (TypeError, ValueError):
            messages = plan.messages
        plan.usd = Decimal(str(round(usd * 100) / 100))
        plan.likes = likes
        plan.messages = messages
        plan.save()
    return JsonResponse({"settings": settings_dto()})
