import json
import uuid

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .auth import error, token_required
from .models import Like, Message, Pass, Report, User
from .utils import (
    blocked_between,
    can_see_likers,
    clean_text,
    esc_html,
    expire_if_needed,
    is_match,
    liked_by,
    me_dto,
    ms,
    notify_user,
    profile_dto,
)


def parse_body(request):
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_user_or_none(id_value):
    try:
        uid = uuid.UUID(str(id_value or ""))
    except (ValueError, AttributeError, TypeError):
        return None
    return User.objects.filter(id=uid).first()


def pair_qs(a, b):
    return Message.objects.filter(Q(sender=a, recipient=b) | Q(sender=b, recipient=a))


def profile_with_flags(other, me):
    dto = profile_dto(other)
    liked = liked_by(me.id, other.id)
    dto["likedByMe"] = liked
    dto["isMatch"] = bool(liked and liked_by(other.id, me.id))
    prefs = other.prefs or {}
    if prefs.get("hidePhotos") and not dto["isMatch"]:
        dto["photos"] = []
    return dto


@csrf_exempt
@token_required
def discover_view(request):
    if request.method != "GET":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    if me.is_staff or me.suspended:
        return JsonResponse({"profiles": []})
    if me.gender == "male" and not me.package_id:
        return JsonResponse({"profiles": [], "locked": True})
    opposite = "male" if me.gender == "female" else "female"
    out = []
    for other in User.objects.filter(gender=opposite, suspended=False).exclude(id=me.id):
        if blocked_between(me, other):
            continue
        prefs = other.prefs or {}
        if prefs.get("profileVisibility") == "Nobody (pause my profile)":
            continue
        dto = profile_with_flags(other, me)
        if prefs.get("profileVisibility") == "Only people I like" and not dto["likedByMe"]:
            continue
        out.append(dto)
    out.sort(key=lambda p: 0 if p["online"] else 1)
    return JsonResponse({"profiles": out[:300]})


@csrf_exempt
@token_required
def like_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    body = parse_body(request)
    to = get_user_or_none(body.get("toId"))
    if not to or to.id == me.id:
        return error("Profile not found.")
    if to.suspended or me.suspended:
        return error("Unavailable.")
    if me.is_staff:
        return error("Admin accounts cannot like profiles.")
    if me.gender and to.gender and me.gender == to.gender:
        return error("You can only like profiles of the opposite gender.")
    if blocked_between(me, to):
        return error("You cannot like this person.")
    existing = Like.objects.filter(from_user=me, to_user=to).first()
    if existing:
        return JsonResponse({
            "ok": True,
            "matched": is_match(me.id, to.id),
            "likesLeft": me.likes_left or 0,
            "messagesLeft": me.messages_left or 0,
            "already": True,
        })
    if me.gender == "male":
        expire_if_needed(me)
        if not me.package_id:
            return error("Choose a package first.")
        if me.likes_left <= 0:
            return error("No likes left in this package — upgrade to keep going.")
        me.likes_left -= 1
        me.save(update_fields=["likes_left"])
    Like.objects.create(from_user=me, to_user=to)
    Pass.objects.filter(from_user=me, to_user=to).delete()
    matched = is_match(me.id, to.id)
    my_prefs = me.prefs or {}
    to_prefs = to.prefs or {}
    if matched:
        if my_prefs.get("notifMatches") is not False:
            notify_user(me, "✨", "New match: <strong>" + esc_html(to.name) + "</strong> — say hello!", "matches")
        if to_prefs.get("notifMatches") is not False:
            notify_user(to, "✨", "New match: <strong>" + esc_html(me.name) + "</strong> — say hello!", "matches")
    elif to_prefs.get("notifLikes") is not False:
        notify_user(to, "♥", "<strong>" + esc_html(me.name) + "</strong> liked your profile", "liked" if can_see_likers(to) else "matches")
    return JsonResponse({"ok": True, "matched": matched, "likesLeft": me.likes_left or 0, "messagesLeft": me.messages_left or 0})


@csrf_exempt
@token_required
def pass_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    to = get_user_or_none(parse_body(request).get("toId"))
    if not to:
        return error("Profile not found.")
    Pass.objects.get_or_create(from_user=me, to_user=to)
    return JsonResponse({"ok": True})


@csrf_exempt
@token_required
def likers_view(request):
    if request.method != "GET":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    if not can_see_likers(me):
        return error("See who liked you with Premium or Elite.")
    out = []
    for like in Like.objects.filter(to_user=me).select_related("from_user"):
        other = like.from_user
        if other.suspended or blocked_between(other, me):
            continue
        # Only show opposite-gender profiles.
        if me.gender and other.gender == me.gender:
            continue
        if is_match(other.id, me.id):
            continue
        dto = profile_dto(other)
        dto["likedByMe"] = liked_by(me.id, other.id)
        out.append(dto)
    return JsonResponse({"profiles": out})


def can_message(me, other):
    """Matches can chat, and so can anyone who already liked me."""
    if not me or not other or me.suspended or other.suspended or blocked_between(me, other):
        return False
    if me.gender and other.gender and me.gender == other.gender:
        return False
    return is_match(me.id, other.id) or liked_by(other.id, me.id)


def _profile_sort_key(m):
    """Sort key: online first, then by last activity recency."""
    p = m["profile"]
    online = p.get("online", False)
    last_at = m.get("_last_at")
    if online and not (m.get("_sort") and m["_sort"] > 0):
        return -1  # online profiles first
    if not online and (m.get("_sort") and m["_sort"] > 0):
        return 1
    if m.get("_sort") and m["_sort"] > 0:
        return m["_sort"].timestamp() if hasattr(m["_sort"], 'timestamp') else 0
    return 0


def match_list(me):
    out_matches = []      # mutual likes (isMatch)
    out_likes = []        # received likes, not sent back
    out_sent_likes = []   # sent likes, not received back
    out_ignored = []      # blocked/ignored profiles

    seen = set()

    # 1. Mutual matches (both liked each other)
    for to_id in me.likes_sent.values_list("to_user_id", flat=True):
        if not is_match(me.id, to_id):
            continue
        other = User.objects.filter(id=to_id).first()
        if not other or other.suspended:
            continue
        if blocked_between(me, other):
            continue
        if me.gender and other.gender == me.gender:
            continue
        if other.id in seen:
            continue
        seen.add(other.id)
        msgs = pair_qs(me, other).order_by("created_at")
        unread = msgs.filter(recipient=me, read_at__isnull=True).count()
        last = msgs.last()
        out_matches.append({
            "type": "match",
            "profile": profile_dto(other),
            "lastText": last.body if last else "Say hello",
            "lastAt": ms(last.created_at) if last else None,
            "unread": unread,
            "isMatch": True,
            "likedYou": True,
            "_sort": last.created_at if last else None,
            "_sub": None,
        })

    # 2. Received likes: users who liked me but I haven't liked back
    for like in Like.objects.filter(to_user=me).select_related("from_user").order_by("-created_at"):
        other = like.from_user
        if other.id in seen or other.suspended or blocked_between(other, me):
            continue
        if me.gender and other.gender == me.gender:
            continue
        if other.id in seen:
            continue
        seen.add(other.id)
        # Check if this is a mutual match
        is_mutual = is_match(me.id, other.id)
        msgs = pair_qs(me, other).order_by("created_at")
        unread = msgs.filter(recipient=me, read_at__isnull=True).count()
        last = msgs.last()
        # This is a "received like" - user liked me but I haven't liked them back
        out_likes.append({
            "type": "like_received",
            "profile": profile_dto(other),
            "lastText": last.body if last else "They liked your profile — say hello",
            "lastAt": ms(last.created_at) if last else ms(like.created_at),
            "unread": unread,
            "isMatch": is_mutual,
            "likedYou": True,
            "_sort": last.created_at if last else ms(like.created_at),
            "_sub": like.created_at,
        })

    # 3. Sent likes: users I liked but who haven't liked me back
    for to_id in me.likes_sent.values_list("to_user_id", flat=True):
        other = User.objects.filter(id=to_id).first()
        if not other or other.suspended:
            continue
        if blocked_between(me, other):
            continue
        if me.gender and other.gender == me.gender:
            continue
        if other.id in seen:
            continue
        seen.add(other.id)
        # Check if they liked me back
        is_mutual = is_match(me.id, other.id)
        liked_by_them = liked_by(other.id, me.id)
        if not liked_by_them:
            # This is a sent like not received back
            msgs = pair_qs(me, other).order_by("created_at")
            unread = msgs.filter(recipient=me, read_at__isnull=True).count()
            last = msgs.last()
            out_sent_likes.append({
                "type": "like_sent",
                "profile": profile_dto(other),
                "lastText": last.body if last else "Say hello",
                "lastAt": ms(last.created_at) if last else None,
                "unread": unread,
                "isMatch": is_mutual,
                "likedYou": False,
                "_sort": last.created_at if last else None,
                "_sub": None,
            })

    # 4. Blocked profiles (passed profiles are not blocked profiles)
    blocked_ids = me.blocks or []
    passed_ids = set(str(x) for x in me.passes_sent.values_list("to_user_id", flat=True))
    for bid in blocked_ids:
        if str(bid) in passed_ids:
            continue
        other = User.objects.filter(id=bid).first()
        if not other or other.suspended:
            continue
        if me.gender and other.gender == me.gender:
            continue
        if other.id in seen:
            continue
        seen.add(other.id)
        out_ignored.append({
            "type": "ignored",
            "profile": profile_dto(other),
            "lastText": "Blocked",
            "lastAt": None,
            "unread": 0,
            "isMatch": False,
            "likedYou": False,
            "_sort": None,
            "_sub": None,
        })

    # Sort each section: online first, then by last activity
    def sort_section(lst):
        def _key(m):
            online = m["profile"].get("online", False)
            sort_val = m.get("_sort")
            if online and not sort_val:
                return -1
            if not online and sort_val:
                return 1
            if sort_val:
                return sort_val.timestamp() if hasattr(sort_val, 'timestamp') else 0
            return 0
        lst.sort(key=_key, reverse=True)

    sort_section(out_matches)
    sort_section(out_likes)
    sort_section(out_sent_likes)
    sort_section(out_ignored)

    # Remove internal fields before returning
    for item in out_matches + out_likes + out_sent_likes + out_ignored:
        item.pop("_sort", None)
        item.pop("_sub", None)

    return {
        "matches": out_matches,
        "likes": out_likes,
        "sent_likes": out_sent_likes,
        "ignored": out_ignored,
    }


@csrf_exempt
@token_required
def matches_view(request):
    if request.method != "GET":
        return error("Method not allowed.", status=405)
    return JsonResponse(match_list(request.user_obj))


@csrf_exempt
@token_required
def thread_view(request, user_id):
    if request.method != "GET":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    other = User.objects.filter(id=user_id).first()
    if not other:
        return error("Profile not found.")
    if not can_message(me, other):
        return error("You can message your matches or people who liked you.")
    pair_qs(me, other).filter(sender=other, recipient=me, read_at__isnull=True).update(read_at=timezone.now())
    messages = [
        {"from": "me" if m.sender_id == me.id else "them", "text": m.body, "ts": ms(m.created_at)}
        for m in pair_qs(me, other).order_by("created_at")
    ]
    return JsonResponse({"with": profile_dto(other), "messages": messages})


@csrf_exempt
@token_required
def send_message_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    body = parse_body(request)
    other = get_user_or_none(body.get("toId"))
    if not other:
        return error("Profile not found.")
    text = str(body.get("text") or "").strip()[:500]
    if not text:
        return error("Write a message first.")
    if me.suspended or other.suspended:
        return error("Unavailable.")
    if blocked_between(me, other):
        return error("You cannot message this person.")
    if not can_message(me, other):
        return error("Messaging opens when you match or when someone likes you.")
    expire_if_needed(me)
    if me.gender == "male":
        if not me.package_id:
            return error("Choose a package first.")
        if me.messages_left <= 0:
            return error("No messages left in your package — upgrade to keep going.")
        me.messages_left -= 1
        me.save(update_fields=["messages_left"])
    msgs = pair_qs(me, other).order_by("created_at")
    count = msgs.count()
    max_thread = getattr(settings, "MAX_THREAD", 1000) if False else 1000
    if count >= max_thread:
        excess_ids = list(msgs.values_list("id", flat=True)[: count - 900])
        Message.objects.filter(id__in=excess_ids).delete()
    msg = Message.objects.create(sender=me, recipient=other, body=text)
    if (other.prefs or {}).get("notifMsgs") is not False:
        notify_user(other, "💬", "<strong>" + esc_html(me.name) + "</strong> sent you a message", "matches")
    return JsonResponse({
        "ok": True,
        "message": {"from": "me", "text": text, "ts": ms(msg.created_at)},
        "likesLeft": me.likes_left or 0,
        "messagesLeft": me.messages_left or 0,
    })


@csrf_exempt
@token_required
def block_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    to = get_user_or_none(parse_body(request).get("toId"))
    if not to or to.id == me.id:
        return error("Profile not found.")
    blocks = list(me.blocks or [])
    if str(to.id) not in blocks:
        blocks.append(str(to.id))
        me.blocks = blocks
        me.save(update_fields=["blocks"])
    Like.objects.filter(from_user=me, to_user=to).delete()
    Like.objects.filter(from_user=to, to_user=me).delete()
    return JsonResponse({"ok": True})


@csrf_exempt
@token_required
def unblock_view(request, user_id):
    if request.method != "DELETE":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    me.blocks = [b for b in (me.blocks or []) if b != str(user_id)]
    me.save(update_fields=["blocks"])
    return JsonResponse({"me": me_dto(me)})


@csrf_exempt
@token_required
def report_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    body = parse_body(request)
    to = get_user_or_none(body.get("toId"))
    if not to:
        return error("Profile not found.")
    detail = clean_text(body.get("reason"), 300) or "No detail given"
    Report.objects.create(reporter=me, reported=to, kind="Report", reason="Reported by a member", detail=detail, status="Open")
    return JsonResponse({"ok": True})


def notif_dto(n):
    return {"id": str(n.id), "icon": n.icon, "html": n.html, "goto": n.goto, "unread": bool(n.unread), "ts": ms(n.created_at)}


@csrf_exempt
@token_required
def notifications_view(request):
    me = request.user_obj
    if request.method == "GET":
        return JsonResponse({"items": [notif_dto(n) for n in me.notifications.all()[:50]]})
    if request.method == "DELETE":
        me.notifications.all().delete()
        return JsonResponse({"unread": 0})
    return error("Method not allowed.", status=405)


@csrf_exempt
@token_required
def notif_read_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    notif_id = parse_body(request).get("id")
    try:
        uid = uuid.UUID(str(notif_id or ""))
    except (ValueError, TypeError):
        uid = None
    if uid:
        me.notifications.filter(id=uid).update(unread=False)
    return JsonResponse({"unread": me.notifications.filter(unread=True).count()})


@csrf_exempt
@token_required
def notif_read_all_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    request.user_obj.notifications.update(unread=False)
    return JsonResponse({"unread": 0})


@csrf_exempt
@token_required
def notif_delete_view(request, notif_id):
    if request.method != "DELETE":
        return error("Method not allowed.", status=405)
    me = request.user_obj
    me.notifications.filter(id=notif_id).delete()
    return JsonResponse({"unread": me.notifications.filter(unread=True).count()})
