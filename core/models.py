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

