from django.http import HttpResponse

from django.conf import settings


class CorsMiddleware:
    """Minimal CORS for the JSON API (the frontend is a separate origin)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def _allowed_origin(self, request):
        origin = request.headers.get("Origin", "")
        if not origin:
            return None
        allowed = getattr(settings, "CORS_ALLOWED_ORIGINS", []) or []
        if "*" in allowed:
            return "*"
        return origin if origin in allowed else None

    def __call__(self, request):
        allowed_origin = self._allowed_origin(request)
        is_api = request.path.startswith("/api/")
        if request.method == "OPTIONS" and is_api and allowed_origin:
            response = HttpResponse(status=204)
            response["Access-Control-Allow-Origin"] = allowed_origin
            response["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
            response["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-Session-Token"
            response["Access-Control-Max-Age"] = "86400"
            return response
        response = self.get_response(request)
        if is_api and allowed_origin:
            response["Access-Control-Allow-Origin"] = allowed_origin
            response["Vary"] = "Origin"
        return response
