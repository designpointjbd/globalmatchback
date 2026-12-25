"""Public SEO pages (server-rendered posts, sitemap, robots) and the
newsletter subscribe/unsubscribe endpoints."""
import json

from django.conf import settings
from django.core.validators import validate_email
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from .auth import error
from .models import LandingPage, Post, Subscriber
from .newsletter import absolute_url, subscribe_email, unsubscribe_subscriber
from .utils import client_ip, rate_ok


def _published_posts():
    return Post.objects.filter(status="published").order_by("-published_at", "-created_at")


@require_GET
def post_list_view(request):
    posts = list(_published_posts()[:100])
    return render(
        request,
        "core/post_list.html",
        {
            "posts": posts,
            "page_title": "%s Blog — stories, tips and news" % (settings.SITE_NAME or "GlobalMatch"),
            "page_description": "GlobalMatch news, matchmaking tips and stories from around the world.",
            "canonical_path": absolute_url(request, reverse("post-list")),
        },
    )


@require_GET
def post_detail_view(request, slug):
    post = get_object_or_404(Post, slug=slug, status="published")
    related = list(_published_posts().exclude(pk=post.pk)[:3])
    return render(
        request,
        "core/post_detail.html",
        {
            "post": post,
            "related_posts": related,
            "page_title": post.effective_meta_title,
            "page_description": post.effective_meta_description,
            "canonical_path": absolute_url(request, post.get_absolute_url()),
        },
    )


@require_GET
def sitemap_view(request):
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]

    def entry(path, lastmod=None, priority="0.7"):
        loc = absolute_url(request, path)
        lines.append("  <url><loc>%s</loc>" % _xml_escape(loc))
        if lastmod is not None:
            lines.append("    <lastmod>%s</lastmod>" % lastmod.date().isoformat())
        lines.append("    <priority>%s</priority></url>" % priority)

    entry(reverse("post-list"), priority="0.8")
    for post in _published_posts():
        entry(post.get_absolute_url(), lastmod=post.published_at or post.updated_at, priority="0.9")
    lines.append("</urlset>")
    return HttpResponse("\n".join(lines), content_type="application/xml")


def _xml_escape(value):
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@require_GET
def robots_view(request):
    sitemap_url = absolute_url(request, reverse("sitemap"))
    body = "User-agent: *\nAllow: /blog/\nDisallow: /admin/\nDisallow: /api/\nSitemap: %s\n" % sitemap_url
    return HttpResponse(body, content_type="text/plain")


@require_GET
def landings_view(request):
    """Public SEO landing pages for the frontend Worker (/lp/<slug>).

    Returns ALL published landing pages as one JSON array in the exact
    schema the Worker renders. Drafts are never included. Managed in
    Django admin (Landing pages); the Worker caches this for ~30s, and
    this response asks caches to keep it for 60s.
    """
    pages = LandingPage.objects.filter(status="published")
    response = JsonResponse([p.to_dto() for p in pages], safe=False)
    response["Cache-Control"] = "public, max-age=60"
    return response


@csrf_exempt
def subscribe_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    if not rate_ok("nl-subscribe:" + client_ip(request), 10, 60):
        return error("Too many attempts. Please try again in a minute.", status=429)
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}
    email = str(body.get("email") or "").strip().lower()
    if not email:
        # Also accept a classic form post.
        email = str(request.POST.get("email") or "").strip().lower()
    try:
        validate_email(email)
    except Exception:
        return error("Please enter a valid email address.")
    source = str(body.get("source") or request.POST.get("source") or "footer")[:40]
    subscribe_email(email, source=source or "footer")
    return JsonResponse({"ok": True, "subscribed": True})


@csrf_exempt
def unsubscribe_api_view(request):
    if request.method != "POST":
        return error("Method not allowed.", status=405)
    if not rate_ok("nl-unsub:" + client_ip(request), 10, 60):
        return error("Too many attempts. Please try again in a minute.", status=429)
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        body = {}
    token = str(body.get("token") or request.POST.get("token") or "").strip()
    email = str(body.get("email") or request.POST.get("email") or "").strip().lower()
    sub = None
    if token:
        sub = Subscriber.objects.filter(token=token).first()
    if sub is None and email:
        sub = Subscriber.objects.filter(email=email).first()
    if sub is None:
        return error("Subscriber not found.", status=404)
    unsubscribe_subscriber(sub)
    return JsonResponse({"ok": True, "unsubscribed": True})


@csrf_exempt
def unsubscribe_page_view(request, token):
    sub = get_object_or_404(Subscriber, token=token)
    done = sub.unsubscribed_at is not None
    if request.method == "POST":
        unsubscribe_subscriber(sub)
        done = True
    return render(
        request,
        "core/unsubscribe.html",
        {"subscriber": sub, "done": done, "page_title": "Unsubscribe — GlobalMatch"},
    )
