import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from config.wsgi import application as django_app


def app(environ, start_response):
    # Vercel rewrites all routes to /api/index.py; the original request path
    # may be lost and Django sees the function path instead. Restore it.
    path = environ.get("PATH_INFO", "") or "/"
    original = (
        environ.get("HTTP_X_VERCEL_ORIGINAL_PATH")
        or environ.get("HTTP_X_ORIGINAL_URL")
        or environ.get("HTTP_X_REWRITE_URL")
    )
    if original:
        path = original
    elif path == "/api/index.py":
        path = "/"
    environ["PATH_INFO"] = path
    qs = environ.get("QUERY_STRING", "")
    environ["REQUEST_URI"] = path + (("?" + qs) if qs else "")
    return django_app(environ, start_response)
