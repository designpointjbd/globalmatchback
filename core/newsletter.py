"""Newsletter sending for published posts.

Rules (as requested):
- A post is emailed only when is_newsletter=True AND it becomes published.
- Recipients are all currently active subscribers at send time: people who
  subscribed after the previous post are included in the next one, and
  unsubscribed emails are always excluded.
- Each post is sent at most once (Post <-> NewsletterSend is one-to-one).
  Re-saving or re-publishing never re-sends; use force=True from the admin
  "Re-send newsletter" action to send again deliberately.
- SMTP settings come from the EmailSettings record in Django admin. While
  email is not configured, publishing still works and the send is recorded
  as "skipped" with instructions, ready to re-run later.
"""
import os

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

LOCAL_BACKENDS = {
    "console": "django.core.mail.backends.console.EmailBackend",
    "filebased": "django.core.mail.backends.filebased.EmailBackend",
    "locmem": "django.core.mail.backends.locmem.EmailBackend",
}


def _solo_settings():
    try:
        from .models import EmailSettings

        return EmailSettings.objects.order_by("created_at").first()
    except Exception:
        # Table may not exist yet during migrations / fresh installs.
        return None


def _env_configured():
    if (settings.EMAIL_BACKEND or "") in LOCAL_BACKENDS:
        return True
    return bool(settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL)


def email_is_configured(es=None):
    if es is None:
        es = _solo_settings()
    if es is not None:
        return es.is_configured
    return _env_configured()


def build_connection(es=None):
    if es is None:
        es = _solo_settings()
    if es is not None:
        if es.backend in LOCAL_BACKENDS:
            kwargs = {}
            if es.backend == "filebased":
                kwargs["file_path"] = settings.EMAIL_FILE_PATH or os.path.join(settings.BASE_DIR, "email-outbox")
            return get_connection(LOCAL_BACKENDS[es.backend], fail_silently=False, **kwargs)
        if es.is_configured:
            return get_connection(
                "django.core.mail.backends.smtp.EmailBackend",
                host=es.host,
                port=es.port or 587,
                username=es.username or None,
                password=es.password or None,
                use_tls=bool(es.use_tls),
                use_ssl=bool(es.use_ssl),
                timeout=es.timeout or 20,
                fail_silently=False,
            )
    if (settings.EMAIL_BACKEND or "") in LOCAL_BACKENDS:
        kwargs = {}
        if settings.EMAIL_BACKEND == "filebased":
            kwargs["file_path"] = settings.EMAIL_FILE_PATH
        return get_connection(LOCAL_BACKENDS[settings.EMAIL_BACKEND], fail_silently=False, **kwargs)
    if settings.EMAIL_HOST:
        return get_connection(
            "django.core.mail.backends.smtp.EmailBackend",
            host=settings.EMAIL_HOST,
            port=settings.EMAIL_PORT or 587,
            username=settings.EMAIL_HOST_USER or None,
            password=settings.EMAIL_HOST_PASSWORD or None,
            use_tls=bool(settings.EMAIL_USE_TLS),
            use_ssl=bool(settings.EMAIL_USE_SSL),
            timeout=settings.EMAIL_TIMEOUT or 20,
            fail_silently=False,
        )
    return get_connection(LOCAL_BACKENDS["console"], fail_silently=False)


def _from_address(es):
    from_email = ""
    from_name = getattr(settings, "SITE_NAME", "GlobalMatch") or "GlobalMatch"
    if es is not None:
        from_email = es.from_email or ""
        if es.from_name:
            from_name = es.from_name
    if not from_email:
        from_email = settings.DEFAULT_FROM_EMAIL or "no-reply@globalmatch.local"
    if from_name:
        return "%s <%s>" % (from_name, from_email)
    return from_email


def absolute_url(request, path):
    base = (getattr(settings, "SITE_BASE_URL", "") or "").rstrip("/")
    if base:
        return base + path
    if request is not None:
        return request.build_absolute_uri(path)
    return path


def subscribe_email(email, source="footer"):
    from .models import Subscriber

    email = (email or "").strip().lower()
    sub = Subscriber.objects.filter(email=email).first()
    if sub is None:
        sub = Subscriber.objects.create(email=email, source=(source or "footer")[:40])
        return sub, True
    if sub.unsubscribed_at is not None:
        # Re-subscribing reactivates the same row/token for future posts.
        sub.unsubscribed_at = None
        sub.save(update_fields=["unsubscribed_at"])
        return sub, False
    return sub, False


def unsubscribe_subscriber(subscriber):
    if subscriber.unsubscribed_at is None:
        subscriber.unsubscribed_at = timezone.now()
        subscriber.save(update_fields=["unsubscribed_at"])
    return subscriber


def _post_paragraphs(post):
    text = post.body or ""
    return [p.strip() for p in text.replace("\r\n", "\n").split("\n\n") if p.strip()]


def send_post_newsletter(post, request=None, force=False):
    """Email a published newsletter post to all active subscribers.

    Returns the NewsletterSend record, or None when the post is not a
    published newsletter post.
    """
    from .models import NewsletterSend, Subscriber

    if not post or not post.is_newsletter or post.status != "published":
        return None

    record = NewsletterSend.objects.filter(post=post).first()
    if record is not None and record.status in ("sending", "sent") and not force:
        return record
    if record is None:
        record = NewsletterSend.objects.create(post=post, status="pending")
    elif force:
        record.status = "pending"
        record.error = ""
        record.sent_at = None
        record.save(update_fields=["status", "error", "sent_at"])

    es = _solo_settings()
    recipients = list(
        Subscriber.objects.filter(unsubscribed_at__isnull=True).order_by("created_at")
    )
    record.recipient_count = len(recipients)
    record.sent_count = 0
    record.failed_count = 0
    record.error = ""
    record.status = "sending"
    record.save(update_fields=["recipient_count", "sent_count", "failed_count", "error", "status"])

    if not email_is_configured(es):
        record.status = "skipped"
        record.error = (
            "Email is not configured yet. Open Django admin -> Email settings, "
            "enter your SMTP host/port/username/password/from address, save, "
            "then use the 'Re-send newsletter' action on this post."
        )
        record.save(update_fields=["status", "error"])
        return record

    subject = post.effective_meta_title
    site_name = getattr(settings, "SITE_NAME", "GlobalMatch") or "GlobalMatch"
    from_address = _from_address(es)
    reply_to = [es.reply_to] if es is not None and es.reply_to else []
    post_path = post.get_absolute_url()
    post_url = absolute_url(request, post_path)
    excerpt = post.excerpt or (post.body or "")[:300]
    paragraphs = _post_paragraphs(post)

    try:
        connection = build_connection(es)
    except Exception as exc:  # misconfigured backend object etc.
        record.status = "failed"
        record.error = str(exc)[:500]
        record.save(update_fields=["status", "error"])
        return record

    sent = 0
    failed = 0
    errors = []
    for sub in recipients:
        if sub.unsubscribed_at is not None:
            continue  # unsubscribed after the recipient list was built
        unsub_url = absolute_url(request, reverse("newsletter-unsubscribe", kwargs={"token": sub.token}))

        text_body = "\n\n".join(
            [
                post.title,
                excerpt,
                "Read the full post: %s" % post_url,
                "",
                "You receive this because you subscribed to %s updates." % site_name,
                "Unsubscribe: %s" % unsub_url,
            ]
        )
        html_paras = "".join("<p>%s</p>" % escape(p).replace("\n", "<br>") for p in paragraphs)
        html_body = (
            '<div style="font-family:Arial,sans-serif;max-width:640px;margin:0 auto;color:#25224e">'
            "<h1 style=\"font-size:24px;margin:0 0 12px\">%s</h1>"
            '<p style="color:#555;font-size:15px">%s</p>'
            '<div style="font-size:16px;line-height:1.6">%s</div>'
            '<p style="margin:24px 0"><a href="%s" style="background:#e11d63;color:#fff;'
            'padding:12px 22px;border-radius:999px;text-decoration:none;font-weight:bold">Read the full post</a></p>'
            '<p style="color:#888;font-size:12px">You receive this because you subscribed to %s updates.<br>'
            '<a href="%s">Unsubscribe</a></p></div>'
            % (escape(post.title), escape(excerpt), html_paras, escape(post_url), escape(site_name), escape(unsub_url))
        )
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=from_address,
            to=[sub.email],
            connection=connection,
            reply_to=reply_to,
        )
        msg.attach_alternative(html_body, "text/html")
        try:
            msg.send(fail_silently=False)
            sent += 1
        except Exception as exc:
            failed += 1
            if len(errors) < 3:
                errors.append("%s: %s" % (sub.email, str(exc)[:200]))

    record.sent_count = sent
    record.failed_count = failed
    record.error = "; ".join(errors)
    if sent > 0:
        record.status = "sent"
        record.sent_at = timezone.now()
    else:
        record.status = "failed"
    record.save(update_fields=["sent_count", "failed_count", "error", "status", "sent_at"])
    return record
