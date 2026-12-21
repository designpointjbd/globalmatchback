import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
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
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="auth_tokens")
    created_at = models.DateTimeField(auto_now_add=True)


class PasswordReset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(db_index=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class Payment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payments")
    pkg = models.CharField(max_length=20)
    usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    local = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bucket = models.CharField(max_length=8, default="USD")
    status = models.CharField(
        max_length=16,
        choices=[("Paid", "Paid"), ("Refunded", "Refunded"), ("Pending", "Pending")],
        default="Paid",
    )
    demo = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"], name="gm_pay_user_created_idx")]


class Like(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="likes_sent")
    to_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="likes_received")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("from_user", "to_user")
        indexes = [
            models.Index(fields=["to_user", "-created_at"], name="gm_like_to_idx"),
            models.Index(fields=["from_user", "-created_at"], name="gm_like_from_idx"),
        ]


class Pass(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    from_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="passes_sent")
    to_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="passes_received")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("from_user", "to_user")
        indexes = [models.Index(fields=["from_user", "-created_at"], name="gm_pass_from_idx")]


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name="messages_sent")
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="messages_received")
    body = models.TextField(max_length=500)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["sender", "recipient", "created_at"], name="gm_msg_pair_idx"),
            models.Index(fields=["recipient", "sender", "created_at"], name="gm_msg_pair_rev_idx"),
        ]


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    icon = models.CharField(max_length=16, blank=True, default="")
    html = models.TextField()
    goto = models.CharField(max_length=32, blank=True, default="")
    unread = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "unread"], name="gm_notif_unread_idx"),
            models.Index(fields=["user", "-created_at"], name="gm_notif_user_created_idx"),
        ]


class Report(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reporter = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reports_sent")
    reported = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports_received")
    kind = models.CharField(max_length=32, default="Report")
    reason = models.CharField(max_length=128, blank=True, default="")
    detail = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=[
            ("Open", "Open"),
            ("In Review", "In Review"),
            ("Resolved", "Resolved"),
            ("Dismissed", "Dismissed"),
            ("Escalated", "Escalated"),
        ],
        default="Open",
    )
    created_at = models.DateTimeField(auto_now_add=True)


def _unique_slug(base, pk=None):
    slug = (slugify(base or "") or "post")[:180]
    candidate = slug
    counter = 2
    qs = Post.objects.all()
    if pk:
        qs = qs.exclude(pk=pk)
    while qs.filter(slug=candidate).exists():
        suffix = "-%s" % counter
        candidate = slug[: 180 - len(suffix)] + suffix
        counter += 1
    return candidate


class Post(models.Model):
    """SEO landing page / blog post, published from Django admin.

    When a post with is_newsletter=True is published, it is emailed to all
    active newsletter subscribers automatically (see core/newsletter.py).
    """

    STATUS_CHOICES = [("draft", "Draft"), ("published", "Published")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True, blank=True, help_text="Leave blank to auto-generate from the title.")
    excerpt = models.CharField(max_length=300, blank=True, default="", help_text="Short summary used in listings, search results and the newsletter email.")
    body = models.TextField(help_text="Post content. Plain text — blank lines become paragraphs.")
    meta_title = models.CharField(max_length=200, blank=True, default="", help_text="Overrides the browser/search title when set.")
    meta_description = models.CharField(max_length=320, blank=True, default="", help_text="Overrides the search-result description when set.")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    is_newsletter = models.BooleanField(default=False, help_text="When published, this post is sent by email to all active subscribers.")
    author = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="posts")
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [models.Index(fields=["status", "-published_at"], name="gm_post_status_pub_idx")]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("post-detail", kwargs={"slug": self.slug})

    @property
    def effective_meta_title(self):
        return self.meta_title or self.title

    @property
    def effective_meta_description(self):
        return self.meta_description or self.excerpt or self.body[:160]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _unique_slug(self.title, self.pk)
        update_fields = kwargs.get("update_fields")
        just_published = False
        if self.pk:
            old = Post.objects.filter(pk=self.pk).values("status").first()
            if old is None:
                # New row (uuid pk is set at instantiation) — being saved
                # straight as published counts as just published.
                just_published = self.status == "published" and (
                    update_fields is None or "status" in update_fields
                )
            elif old["status"] != "published" and self.status == "published":
                just_published = update_fields is None or "status" in update_fields
        if self.status == "published" and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)
        if just_published and self.is_newsletter:
            # Never let email problems break publishing.
            try:
                from .newsletter import send_post_newsletter

                send_post_newsletter(self)
            except Exception:
                pass


def _default_subscriber_token():
    return uuid.uuid4().hex


class Subscriber(models.Model):
    """Newsletter subscriber. Active until unsubscribed_at is set."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, db_index=True)
    token = models.CharField(max_length=64, unique=True, default=_default_subscriber_token, db_index=True)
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

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)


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
    timeout = models.PositiveIntegerField(default=20)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Email settings"
        verbose_name_plural = "Email settings"

    def __str__(self):
        return "Email settings (%s)" % self.get_backend_display()

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by("created_at").first()
        if obj is None:
            obj = cls.objects.create()
        return obj

    @property
    def is_configured(self):
        if self.backend in ("console", "filebased", "locmem"):
            return True
        return bool(self.host and self.from_email)


class NewsletterSend(models.Model):
    """One row per post emailed to subscribers — also the idempotency guard
    so re-saving/re-publishing a post never sends it twice."""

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
        return "Newsletter: %s (%s)" % (self.post.title, self.status)

    class Meta:
        ordering = ["-created_at"]
