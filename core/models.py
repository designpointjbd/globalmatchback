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


