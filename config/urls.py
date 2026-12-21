from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from core import views_public


def health_root(request):
    return JsonResponse({"ok": True, "service": "globalmatch-api", "docs": "See README.md"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("core.urls")),
    path("blog/", views_public.post_list_view, name="post-list"),
    path("blog/<slug:slug>/", views_public.post_detail_view, name="post-detail"),
    path("newsletter/unsubscribe/<str:token>/", views_public.unsubscribe_page_view, name="newsletter-unsubscribe"),
    path("sitemap.xml", views_public.sitemap_view, name="sitemap"),
    path("robots.txt", views_public.robots_view, name="robots"),
    path("", health_root),
]
