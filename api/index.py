import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from config.wsgi import application as django_app

# One-time production setup helper. Set RUN_MIGRATIONS=1 in Vercel, deploy,
# then hit any endpoint to create/upgrade tables and seed default packages.
# Remove the variable afterwards; normal requests never run migrations.
if os.environ.get("RUN_MIGRATIONS", "").strip().lower() in ("1", "true", "yes", "on"):
    import django
    from django.core.management import call_command

    django.setup()
    call_command("migrate", interactive=False)
    call_command("seed_packages")


def app(environ, start_response):
    # Vercel rewrites all routes to /api/index.py; the original request path
    # may be lost and Django sees the function path instead. Restore it.
    path = environ.get("PATH_INFO", "") or "/"
    original = (
        environ.get("HTTP_X_VERCEL_ORIGINAL_PATH")
        or environ.get("HTTP_X_ORIGINAL_URL")
        or environ.get("HTTP_X_REWRITE_URL")
        or environ.get("HTTP_X_FORWARDED_URI")
        or environ.get("HTTP_X_FORWARDED_PATH")
    )
    if not original and path == "/api/index.py":
        req = environ.get("REQUEST_URI") or environ.get("RAW_URI") or ""
        if req and req != "/api/index.py":
            original = req.split("?", 1)[0]
    if original:
        path = original.split("?", 1)[0]
    elif path == "/api/index.py":
        # Fallback: if Vercel hid the original path, default to root so the
        # health page works; API routes should be recovered by the headers above.
        path = "/"
    environ["SCRIPT_NAME"] = ""
    environ["PATH_INFO"] = path
    qs = environ.get("QUERY_STRING", "")
    environ["REQUEST_URI"] = path + (("?" + qs) if qs else "")
    return django_app(environ, start_response)
