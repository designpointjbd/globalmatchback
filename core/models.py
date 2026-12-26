import ast
import json
import re
import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


def default_prefs():
    return {
        "notifLikes": True,
        "notifMsgs": True,
        "notifMatches": True,
        "notifPkg": True,
        "profileVisibility": "Everyone",
        "hidePhotos": False,
        "showOnline": True,
    }


class Package(models.Model):
    code = models.CharField(max_length=20, primary_key=True)
    name = models.CharField(max_length=40)
    usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    likes = models.PositiveIntegerField(default=0)
    messages = models.PositiveIntegerField(default=0)
    sort = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort"]

    def __str__(self):
        return self.code


class UserManager(BaseUserManager):
    def create_user(self, email, name, password=None, **extra):
        if not email:
            raise ValueError("Email is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, name=name, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, name, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_active", True)
        return self.create_user(email, name, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=40)
    gender = models.CharField(max_length=10, choices=[("female", "Female"), ("male", "Male")], default="female")
    age = models.PositiveSmallIntegerField(default=18)
    country = models.CharField(max_length=2, default="US")
    language = models.CharField(max_length=8, default="en")
    city = models.CharField(max_length=40, blank=True, default="")
    job = models.CharField(max_length=60, blank=True, default="")
    bio = models.TextField(blank=True, default="", max_length=300)
    hashtags = models.JSONField(default=list, blank=True)
    photos = models.JSONField(default=list, blank=True)
    verified = models.BooleanField(default=False)
    featured = models.BooleanField(default=False)
    suspended = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    package = models.ForeignKey(Package, null=True, blank=True, on_delete=models.SET_NULL, related_name="users")
    pkg_expires_at = models.DateTimeField(null=True, blank=True)
    pkg_reminded_for = models.DateTimeField(null=True, blank=True)
    likes_left = models.PositiveIntegerField(default=0)
    messages_left = models.PositiveIntegerField(default=0)
    last_active_at = models.DateTimeField(null=True, blank=True)
    prefs = models.JSONField(default=default_prefs, blank=True)
    blocks = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.email

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name

    @property
    def package_code(self):
        return self.package_id if self.package_id else None


class AuthToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key_hash = models.CharField(max_length=64, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="auth_tokens")

    def __str__(self):
        return f"token:{self.user_id}"


class PasswordReset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(db_index=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class Like(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    from_user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="likes_sent")
    to_user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="likes_received")

    class Meta:
        indexes = [
            models.Index(fields=["to_user", "-created_at"], name="gm_like_to_idx"),
            models.Index(fields=["from_user", "-created_at"], name="gm_like_from_idx"),
        ]
        unique_together = [("from_user", "to_user")]


class Pass(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    from_user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="passes_sent")
    to_user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="passes_received")

    class Meta:
        indexes = [models.Index(fields=["from_user", "-created_at"], name="gm_pass_from_idx")]
        unique_together = [("from_user", "to_user")]


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    body = models.TextField(max_length=500)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    recipient = models.ForeignKey("User", on_delete=models.CASCADE, related_name="messages_received")
    sender = models.ForeignKey("User", on_delete=models.CASCADE, related_name="messages_sent")

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["sender", "recipient", "created_at"], name="gm_msg_pair_idx"),
            models.Index(fields=["recipient", "sender", "created_at"], name="gm_msg_pair_rev_idx"),
        ]


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    icon = models.CharField(max_length=16, blank=True, default="")
    html = models.TextField()
    goto = models.CharField(max_length=32, blank=True, default="")
    unread = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="notifications")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "unread"], name="gm_notif_unread_idx"),
            models.Index(fields=["user", "-created_at"], name="gm_notif_user_created_idx"),
        ]


class Payment(models.Model):
    STATUS_CHOICES = [("Paid", "Paid"), ("Refunded", "Refunded"), ("Pending", "Pending")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pkg = models.CharField(max_length=20)
    usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    local = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bucket = models.CharField(max_length=8, default="USD")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="Paid")
    demo = models.BooleanField(default=True)
    provider = models.CharField(max_length=32, blank=True, default="")
    provider_ref = models.CharField(max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="payments")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"], name="gm_pay_user_created_idx")]


class Report(models.Model):
    STATUS_CHOICES = [
        ("Open", "Open"),
        ("In Review", "In Review"),
        ("Resolved", "Resolved"),
        ("Dismissed", "Dismissed"),
        ("Escalated", "Escalated"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=32, default="Report")
    reason = models.CharField(max_length=128, blank=True, default="")
    detail = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="Open")
    created_at = models.DateTimeField(auto_now_add=True)
    reported = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports_received")
    reporter = models.ForeignKey("User", on_delete=models.CASCADE, related_name="reports_sent")

    class Meta:
        ordering = ["-created_at"]


def _default_subscriber_token():
    import secrets
    return secrets.token_urlsafe(32)


class Post(models.Model):
    STATUS_CHOICES = [("draft", "Draft"), ("published", "Published")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True, help_text="Leave blank to auto-generate from the title.")
    excerpt = models.CharField(max_length=300, blank=True, default="", help_text="Short summary used in listings, search results and the newsletter email.")
    body = models.TextField(help_text="Post content. Plain text - blank lines become paragraphs.")
    meta_title = models.CharField(max_length=200, blank=True, default="", help_text="Overrides the browser/search title when set.")
    meta_description = models.CharField(max_length=320, blank=True, default="", help_text="Overrides the search-result description when set.")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    is_newsletter = models.BooleanField(default=False, help_text="When published, this post is sent by email to all active subscribers.")
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    author = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="posts")

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [models.Index(fields=["status", "-published_at"], name="gm_post_status_pub_idx")]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:180] or "post"
            slug = base
            n = 2
            while Post.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                slug = f"{base}-{n}"
                n += 1
            self.slug = slug
        if self.status == "published" and self.published_at is None:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("post-detail", kwargs={"slug": self.slug})

    @property
    def effective_meta_title(self):
        return self.meta_title or self.title

    @property
    def effective_meta_description(self):
        return self.meta_description or self.excerpt or (self.body or "")[:160]


class Subscriber(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, db_index=True)
    token = models.CharField(max_length=64, unique=True, db_index=True, default=_default_subscriber_token)
    source = models.CharField(max_length=40, blank=True, default="footer")
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.email

    @property
    def is_active(self):
        return self.unsubscribed_at is None


class EmailSettings(models.Model):
    """Singleton SMTP/email settings, editable in Django admin.

    Publishing a newsletter never depends on these being filled in: while the
    SMTP backend is selected but no host/from-address is set, sends are
    recorded as "skipped" and can be re-run from the admin later.
    """

    BACKEND_CHOICES = [
        ("smtp", "SMTP (real email)"),
        ("console", "Console (local development)"),
        ("filebased", "File (local development)"),
        ("locmem", "In-memory (testing)"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    backend = models.CharField(max_length=16, choices=BACKEND_CHOICES, default="smtp")
    host = models.CharField(max_length=255, blank=True, default="", help_text="SMTP server host, e.g. smtp.gmail.com")
    port = models.PositiveIntegerField(default=587)
    username = models.CharField(max_length=255, blank=True, default="")
    password = models.CharField(max_length=255, blank=True, default="", help_text="Leave blank when editing to keep the saved password.")
    use_tls = models.BooleanField(default=True)
    use_ssl = models.BooleanField(default=False)
    from_email = models.CharField(max_length=254, blank=True, default="", help_text="Sender address subscribers will see, e.g. hello@your-domain.com")
    from_name = models.CharField(max_length=120, blank=True, default="GlobalMatch")
    reply_to = models.CharField(max_length=254, blank=True, default="")
    site_name = models.CharField(max_length=200, blank=True, default="GlobalMatch", help_text="Site display name shown in headers and branding")
    logo_dark = models.CharField(max_length=255, blank=True, default="", help_text="Logo image path (dark mode), relative to static/")
    logo_light = models.CharField(max_length=255, blank=True, default="", help_text="Logo image path (light mode), relative to static/")
    favicon = models.CharField(max_length=255, blank=True, default="", help_text="Favicon image path, relative to static/")
    contact_phone = models.CharField(max_length=50, blank=True, default="", help_text="Contact phone number displayed in footer")
    contact_email = models.CharField(max_length=254, blank=True, default="", help_text="Contact email address displayed in footer")
    site_url = models.CharField(max_length=255, blank=True, default="", help_text="Site URL, e.g. seekbride.com")
    admin_email = models.CharField(max_length=254, blank=True, default="", help_text="Admin contact email address")
    timeout = models.PositiveIntegerField(default=20)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Email settings"
        verbose_name_plural = "Email settings"

    def __str__(self):
        return "Email settings (%s)" % self.get_backend_display()

    @property
    def is_configured(self):
        if self.backend in ("console", "filebased", "locmem"):
            return True
        return bool(self.host and self.from_email)

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by("created_at").first()
        if obj is None:
            obj = cls.objects.create(backend="smtp", from_name="GlobalMatch")
        return obj


class NewsletterSend(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("sending", "Sending"),
        ("sent", "Sent"),
        ("failed", "Failed"),
        ("skipped", "Skipped (email not configured)"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name="newsletter_send")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    recipient_count = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.post_id} ({self.status})"


_LANDING_FIELDS = ("keywords", "intro", "features", "faqs")

_LANDING_SHAPE_HINTS = {
    "keywords": 'a JSON list of strings like ["dating in italy", "meet italian singles"]',
    "intro": 'a JSON list of paragraph strings like ["First paragraph...", "Second paragraph..."]',
    "features": 'a JSON list like [{"title": "Heading", "text": "Paragraph"}]',
    "faqs": 'a JSON list like [{"q": "Question?", "a": "Answer."}]',
}


def _landing_shape_error(kind):
    return ValidationError(
        "Must be %s, or plain text (see the help text below the field)." % _LANDING_SHAPE_HINTS[kind]
    )


def _landing_blocks(text):
    return [b.strip() for b in re.split(r"\n[ \t]*\n", text.strip()) if b.strip()]


def _landing_join(lines):
    return " ".join(" ".join(line.split()) for line in lines if line.strip()).strip()


def _validate_landing_list(value, kind):
    """Normalize an already-parsed list value, or raise ValidationError."""
    if not isinstance(value, list):
        raise _landing_shape_error(kind)
    if kind in ("keywords", "intro"):
        if any(not isinstance(v, str) for v in value):
            raise _landing_shape_error(kind)
        return [v.strip() for v in value if v.strip()]
    key1, key2 = ("title", "text") if kind == "features" else ("q", "a")
    out = []
    for item in value:
        if not isinstance(item, dict) or key1 not in item or key2 not in item:
            raise _landing_shape_error(kind)
        out.append({key1: str(item[key1]).strip(), key2: str(item[key2]).strip()})
    return out


def _parse_landing_plain(text, kind):
    """Parse plain-text editing format for a landing list field.

    keywords: one per line (commas also separate).
    intro: paragraphs separated by a blank line.
    features/faqs: blocks separated by a blank line; first line of each
    block is the heading/question, the rest is the paragraph/answer.
    Single-line "Heading: text" (features) and "Question? Answer"
    (faqs) blocks are also split.
    """
    text = (text or "").strip()
    if not text:
        return []
    if kind == "keywords":
        out = []
        for line in text.splitlines():
            for part in line.split(","):
                part = re.sub(r"^[-•*]\s*", "", part.strip()).strip()
                if part:
                    out.append(part)
        return out
    blocks = _landing_blocks(text)
    if kind == "intro":
        return [_landing_join(b.splitlines()) for b in blocks]
    key1, key2 = ("title", "text") if kind == "features" else ("q", "a")
    out = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        first = re.sub(r"^#{1,6}\s*", "", lines[0]).strip()
        if kind == "faqs":
            first = re.sub(r"^(q|question)\s*:\s*", "", first, flags=re.I)
        body = ""
        if len(lines) == 1:
            if kind == "features":
                m = re.match(r"^([^:]{2,80}):\s+(.+)$", first)
                if m:
                    first, body = m.group(1).strip(), m.group(2).strip()
            else:
                m = re.match(r"^(.+?\?)\s+(.+)$", first)
                if m:
                    first, body = m.group(1).strip(), m.group(2).strip()
        else:
            rest = lines[1:]
            if kind == "faqs" and rest:
                rest[0] = re.sub(r"^(a|answer)\s*:\s*", "", rest[0], flags=re.I)
            body = _landing_join(rest)
            if first.endswith(":"):
                first = first[:-1].strip()
        out.append({key1: first, key2: body})
    return out


def parse_landing_field(value, kind):
    """Accept a JSON value/string or plain text for a LandingPage list
    field (kind is one of _LANDING_FIELDS); return the normalized list.
    Raises ValidationError for text that looks like broken JSON or has
    the wrong shape."""
    if value is None:
        return []
    if isinstance(value, list):
        return _validate_landing_list(value, kind)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text[0] in "[{":
            parsed = None
            ok = False
            for loader in (json.loads, ast.literal_eval):
                try:
                    parsed = loader(text)
                    ok = True
                    break
                except Exception:
                    pass
            if not ok:
                raise ValidationError(
                    "That looks like JSON but could not be read. Fix the JSON, "
                    "or replace it with plain text (see the help text below the field)."
                )
            if isinstance(parsed, str):
                return _parse_landing_plain(parsed, kind)
            return _validate_landing_list(parsed, kind)
        return _parse_landing_plain(text, kind)
    raise _landing_shape_error(kind)


def _landing_value(value, kind):
    """Safe version of parse_landing_field for serialization: never
    raises, falls back to a plain-text parse of the raw value."""
    try:
        return parse_landing_field(value, kind)
    except Exception:
        try:
            return _parse_landing_plain(str(value or ""), kind)
        except Exception:
            return []


class LandingPage(models.Model):
    """SEO landing page, edited in Django admin.

    The frontend Worker renders /lp/<slug> from these rows via the public
    GET /api/landings/ endpoint (see views_public.landings_view). JSON
    shapes: keywords/intro are lists of strings, features is a list of
    {"title": ..., "text": ...} dicts, faqs a list of {"q": ..., "a": ...}.
    In the admin and in clean()/save() those fields also accept plain
    text (see parse_landing_field); stored values are always lists.
    """

    STATUS_CHOICES = [("draft", "Draft"), ("published", "Published")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, blank=True, default="", help_text="Short admin-only label, e.g. 'Dating in Italy'. Not shown on the page.")
    slug = models.SlugField(max_length=120, unique=True, blank=True, help_text="URL name: lowercase letters, numbers and hyphens only, e.g. dating-in-italy. Leave blank to auto-generate from the page name/heading.")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft", help_text="Only Published pages are live at /lp/<slug>.")
    meta_title = models.CharField(max_length=200, help_text="Browser tab title + Google result title. Aim 50-60 characters.")
    meta_description = models.CharField(max_length=320, help_text="Google result snippet. Aim 140-160 characters.")
    keywords = models.JSONField(default=list, blank=True, help_text='JSON list of strings, e.g. ["dating in italy", "meet italian singles"] — or plain text, one keyword per line (commas also work).')
    featured_image = models.CharField(max_length=255, blank=True, default="", help_text="Image path on the site like /images/hero-1.webp, or a full https:// URL. Blank uses /images/hero-1.webp.")
    featured_image_alt = models.CharField(max_length=255, blank=True, default="", help_text="Describe the featured image (accessibility + SEO).")
    h1 = models.CharField(max_length=200, help_text="Main heading shown at the top of the page.")
    intro = models.JSONField(default=list, blank=True, help_text='JSON list of paragraph strings, e.g. ["First paragraph...", "Second paragraph..."] — or plain text paragraphs separated by a blank line.')
    features = models.JSONField(default=list, blank=True, help_text='JSON list of sections, e.g. [{"title": "Heading", "text": "Paragraph"}] — or plain text: heading on its own line, paragraph below it, blank line between sections.')
    faqs = models.JSONField(default=list, blank=True, help_text='JSON list of questions, e.g. [{"q": "Question?", "a": "Answer."}] — or plain text: question on its own line, answer below it, blank line between pairs. Also used as FAQ structured data.')
    noindex = models.BooleanField(default=False, help_text="Hide from search engines and the sitemap, but keep the page reachable by link.")
    sort = models.PositiveIntegerField(default=0, help_text="Ordering in the sitemap/API (lower first).")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort", "slug"]

    def __str__(self):
        return self.name or self.h1 or self.slug or "Landing page"

    def save(self, *args, **kwargs):
        # Plain-text values (seed/shell/admin bypassing clean) become
        # lists before storage; broken JSON is left for clean() to report.
        for kind in _LANDING_FIELDS:
            val = getattr(self, kind)
            if isinstance(val, str) and val.strip():
                try:
                    setattr(self, kind, parse_landing_field(val, kind))
                except ValidationError:
                    pass
        if not self.slug:
            base = slugify(self.name or self.h1)[:110] or "page"
            slug = base
            n = 2
            while LandingPage.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                slug = "%s-%s" % (base, n)
                n += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        errors = {}
        for kind in _LANDING_FIELDS:
            try:
                setattr(self, kind, parse_landing_field(getattr(self, kind), kind))
            except ValidationError as exc:
                errors[kind] = exc.messages[0] if exc.messages else "Invalid value."
        if errors:
            raise ValidationError(errors)

    def to_dto(self):
        """Serialize to the exact schema the frontend Worker renders."""
        return {
            "slug": self.slug,
            "draft": False,
            "metaTitle": self.meta_title,
            "metaDescription": self.meta_description,
            "keywords": [str(k) for k in _landing_value(self.keywords, "keywords")],
            "featuredImage": self.featured_image,
            "featuredImageAlt": self.featured_image_alt,
            "h1": self.h1,
            "intro": [str(p) for p in _landing_value(self.intro, "intro")],
            "features": [
                {"title": str(f.get("title") or ""), "text": str(f.get("text") or "")}
                for f in _landing_value(self.features, "features")
                if isinstance(f, dict)
            ],
            "faqs": [
                {"q": str(f.get("q") or ""), "a": str(f.get("a") or "")}
                for f in _landing_value(self.faqs, "faqs")
                if isinstance(f, dict)
            ],
            "noindex": bool(self.noindex),
            "updated": self.updated_at.date().isoformat() if self.updated_at else "",
        }

