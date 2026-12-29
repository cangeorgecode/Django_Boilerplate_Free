"""Rate limiting on the OAuth login/callback endpoints and the public pages.
django-ratelimit core is used directly so one middleware covers allauth's
views too (we don't control their decorators). Cache is Redis in production,
locmem in dev. Excess returns 429 with a plain page."""
from django.conf import settings
from django.http import HttpResponse
from django_ratelimit.core import is_ratelimited

PUBLIC_PATHS = {"/", "/terms/", "/privacy/"}


class RateLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method not in ("GET", "HEAD", "POST"):
            return self.get_response(request)

        path = request.path
        group = None
        rate = None
        if path.startswith("/accounts/") and (
            "login" in path or "callback" in path or path.startswith("/accounts/signup")
        ):
            group = "auth"
            rate = getattr(settings, "RATE_LIMIT_AUTH", "20/m")
        elif path in PUBLIC_PATHS:
            group = "public"
            rate = getattr(settings, "RATE_LIMIT_PUBLIC", "60/m")

        if group and is_ratelimited(
            request,
            group="rl_" + group,
            key="ip",
            rate=rate,
            increment=True,
        ):
            return HttpResponse(
                "Too many requests. Please slow down and try again shortly.",
                status=429,
                content_type="text/plain",
            )
        return self.get_response(request)
