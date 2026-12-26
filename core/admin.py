import json

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import path, reverse
from django.utils import timezone

from .models import EmailSettings, LandingPage, NewsletterSend, Post, Subscriber, User, Package, Payment, Like, Message, Report, parse_landing_field
from .newsletter import build_connection, send_post_newsletter, unsubscribe_subscriber


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "is_newsletter", "published_at", "updated_at")
    list_filter = ("status", "is_newsletter", "published_at")
    search_fields = ("title", "slug", "excerpt", "body")
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("published_at", "created_at", "updated_at")
    fields = (
        "title",
        "slug",
        "excerpt",
        "body",
        "meta_title",
        "meta_description",
        "status",
        "is_newsletter",
        "author",
        "published_at",
        "created_at",
        "updated_at",
    )
    actions = ("publish_posts", "resend_newsletter")

    @admin.action(description="Publish selected posts (sends newsletter if ticked)")
    def publish_posts(self, request, queryset):
        count = 0
        for post in queryset:
            post.status = "published"
            post.save()
            count += 1
        self.message_user(request, "Published %s post(s)." % count, messages.SUCCESS)

    @admin.action(description="Re-send newsletter for selected published posts")
    def resend_newsletter(self, request, queryset):
        sent = 0
        for post in queryset:
            if post.status != "published" or not post.is_newsletter:
                continue
            record = send_post_newsletter(post, request=request, force=True)
            if record is not None:
                sent += 1
                if record.status == "skipped":
                    self.message_user(request, "Skipped '%s': email is not configured yet." % post.title, messages.WARNING)
                elif record.status == "failed":
                    self.message_user(request, "'%s' failed: %s" % (post.title, record.error[:200]), messages.ERROR)
        if sent:
            self.message_user(request, "Newsletter send processed for %s post(s). See Newsletter sends." % sent, messages.SUCCESS)


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    list_display = ("email", "active_display", "source", "created_at", "unsubscribed_at")
    list_filter = ("source", "unsubscribed_at")
    search_fields = ("email",)
    readonly_fields = ("token", "created_at")
    actions = ("unsubscribe_selected", "resubscribe_selected")

    @admin.display(description="Status", ordering="unsubscribed_at")
    def active_display(self, obj):
        return "Active" if obj.unsubscribed_at is None else "Unsubscribed"

    @admin.action(description="Unsubscribe selected")
    def unsubscribe_selected(self, request, queryset):
        count = 0
        for sub in queryset:
            unsubscribe_subscriber(sub)
            count += 1
        self.message_user(request, "Unsubscribed %s subscriber(s)." % count, messages.SUCCESS)

    @admin.action(description="Re-subscribe selected")
    def resubscribe_selected(self, request, queryset):
        count = queryset.update(unsubscribed_at=None)
        self.message_user(request, "Re-subscribed %s subscriber(s)." % count, messages.SUCCESS)


@admin.register(NewsletterSend)
class NewsletterSendAdmin(admin.ModelAdmin):
    list_display = ("post", "status", "recipient_count", "sent_count", "failed_count", "sent_at")
    list_filter = ("status", "sent_at")
    search_fields = ("post__title", "error")
    readonly_fields = ("post", "status", "recipient_count", "sent_count", "failed_count", "error", "created_at", "sent_at")

    def has_add_permission(self, request):
        return False


class EmailSettingsForm(forms.ModelForm):
    password = forms.CharField(
        required=False,
        label="Password",
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to keep the currently saved password.",
    )

    class Meta:
        model = EmailSettings
        fields = (
            "backend",
            "host",
            "port",
            "username",
            "password",
            "use_tls",
            "use_ssl",
            "from_email",
            "from_name",
            "reply_to",
            "timeout",
            "site_name",
            "logo_dark",
            "logo_light",
            "favicon",
            "contact_phone",
            "contact_email",
            "site_url",
            "admin_email",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["password"] = ""

    def clean_password(self):
        value = self.cleaned_data.get("password") or ""
        if not value:
            return self.instance.password or ""
        return value


@admin.register(EmailSettings)
class EmailSettingsAdmin(admin.ModelAdmin):
    form = EmailSettingsForm
    list_display = ("backend", "host", "port", "from_email", "updated_at")
    readonly_fields = ("created_at", "updated_at")

    def has_add_permission(self, request):
        return not EmailSettings.objects.exists()

    def changelist_view(self, request, extra_context=None):
        obj = EmailSettings.get_solo()
        url = reverse("admin:core_emailsettings_change", args=[obj.pk])
        return HttpResponseRedirect(url)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context["test_email_url"] = reverse("admin:core_emailsettings_test-email")
        return super().changeform_view(request, object_id, form_url, extra_context=extra_context)

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "test-email/",
                self.admin_site.admin_view(self.test_email_view),
                name="core_emailsettings_test-email",
            )
        ]
        return custom + urls

    def test_email_view(self, request):
        es = EmailSettings.get_solo()
        if request.method == "POST":
            to_email = (request.POST.get("email") or "").strip()
            if to_email:
                try:
                    conn = build_connection(es)
                    msg = EmailMessage(
                        subject="GlobalMatch email test",
                        body="This is a test email from GlobalMatch. If you can read this, your email settings work.",
                        from_email=es.from_email or None or "no-reply@globalmatch.local",
                        to=[to_email],
                        connection=conn,
                    )
                    msg.send(fail_silently=False)
                    messages.success(request, "Test email sent to %s." % to_email)
                except Exception as exc:
                    messages.error(request, "Sending failed: %s" % exc)
            return HttpResponseRedirect(reverse("admin:core_emailsettings_test-email"))
        context = {
            **self.admin_site.each_context(request),
            "title": "Send test email",
            "email_settings": es,
            "opts": self.model._meta,
        }
        return render(request, "admin/core/emailsettings/test_email.html", context)


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "name", "gender", "is_staff", "is_active", "created_at")
    search_fields = ("email", "name")
    list_filter = ("gender", "is_staff", "is_active")
    date_hierarchy = "created_at"


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "usd", "likes", "messages", "sort")
    search_fields = ("code", "name")
    list_filter = ("sort",)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("user", "pkg", "status", "created_at")
    list_filter = ("status", "pkg")
    search_fields = ("user__email", "pkg")


@admin.register(Like)
class LikeAdmin(admin.ModelAdmin):
    list_display = ("from_user", "to_user", "created_at")
    list_filter = ("created_at",)
    search_fields = ("from_user__email", "to_user__email")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("sender", "recipient", "created_at", "read_at")
    list_filter = ("read_at", "created_at")
    search_fields = ("sender__email", "recipient__email", "body")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("kind", "status", "created_at", "reported")
    list_filter = ("status", "kind")
    search_fields = ("kind", "reason")


class LandingPageAdminForm(forms.ModelForm):
    """Landing list fields accept JSON or plain text in the admin.

    Django's JSONField form field only accepts JSON ("Enter a valid
    JSON."), so these four fields are plain textareas here; each value
    is converted by parse_landing_field (JSON still works unchanged,
    plain text follows the formats in the field help text). Existing
    list values are shown as readable JSON when editing.
    """

    keywords = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 4}))
    intro = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 8}))
    features = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 10}))
    faqs = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 10}))

    class Meta:
        model = LandingPage
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("keywords", "intro", "features", "faqs"):
            self.fields[name].help_text = LandingPage._meta.get_field(name).help_text
        if not self.is_bound:
            for name in ("keywords", "intro", "features", "faqs"):
                val = getattr(self.instance, name, None)
                self.fields[name].initial = (
                    json.dumps(val, ensure_ascii=False, indent=2) if val else ""
                )

    def _clean_landing(self, name):
        try:
            return parse_landing_field(self.cleaned_data.get(name), name)
        except ValidationError as exc:
            raise forms.ValidationError(exc.messages[0] if exc.messages else "Invalid value.")

    def clean_keywords(self):
        return self._clean_landing("keywords")

    def clean_intro(self):
        return self._clean_landing("intro")

    def clean_features(self):
        return self._clean_landing("features")

    def clean_faqs(self):
        return self._clean_landing("faqs")


@admin.register(LandingPage)
class LandingPageAdmin(admin.ModelAdmin):
    form = LandingPageAdminForm
    list_display = ("name", "slug", "status", "noindex", "sort", "updated_at")
    list_filter = ("status", "noindex")
    search_fields = ("name", "slug", "h1", "meta_title", "meta_description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {
            "fields": ("name", "slug", "status"),
        }),
        ("SEO", {
            "fields": ("meta_title", "meta_description", "keywords", "noindex"),
        }),
        ("Content", {
            "fields": ("h1", "intro", "features", "faqs"),
        }),
        ("Featured image", {
            "fields": ("featured_image", "featured_image_alt"),
        }),
        ("Ordering & dates", {
            "fields": ("sort", "created_at", "updated_at"),
        }),
    )
    actions = ("publish_pages", "unpublish_pages")

    @admin.action(description="Publish selected landing pages")
    def publish_pages(self, request, queryset):
        count = queryset.update(status="published")
        self.message_user(request, "Published %s landing page(s). Live at /lp/<slug> within a minute." % count, messages.SUCCESS)

    @admin.action(description="Move selected landing pages to Draft")
    def unpublish_pages(self, request, queryset):
        count = queryset.update(status="draft")
        self.message_user(request, "Moved %s landing page(s) to Draft (offline)." % count, messages.SUCCESS)
