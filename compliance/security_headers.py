"""
Defence-in-depth HTTP security headers.

Django's own ``SecurityMiddleware`` covers HSTS, content-type sniffing and
the legacy XSS filter. On top of that we want a set of banking-grade
headers that make the app pass an external security scan:

* **Content-Security-Policy** — deny framing, restrict script origins.
* **Permissions-Policy** — kill sensors/microphone/geolocation access for
  anyone who embeds or opens the app.
* **Referrer-Policy** — stop leaking full URLs (which sometimes contain
  IDs) to third-party services.
* **Cross-Origin-Opener-Policy** / **Cross-Origin-Resource-Policy** —
  mitigate Spectre-class side-channels.
* **X-Content-Type-Options** / **X-Frame-Options** — belt-and-braces in
  case the browser doesn't honour CSP.
* **Strict-Transport-Security** — only applied when the request came in
  over HTTPS, to avoid cache-poisoning local dev.
* **Cache-Control: no-store** — for any JSON API response so account data
  never lingers in a shared proxy.

Headers are tunable from settings so the CSP can be relaxed for
browsable-DRF / Swagger UI in dev without hand-editing this file.
"""
from __future__ import annotations

from django.conf import settings


DEFAULT_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "font-src 'self' data:; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "base-uri 'self'; "
    "object-src 'none'"
)

# Allow Swagger-UI/ReDoc to load inline scripts + the unpkg CDN they
# default to. drf-spectacular ships its assets from /static but the
# browsable-DRF templates use inline scripts.
DOCS_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob: https:; "
    "style-src 'self' 'unsafe-inline' https:; "
    "script-src 'self' 'unsafe-inline' https:; "
    "connect-src 'self' https:; "
    "font-src 'self' data: https:; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "base-uri 'self'; "
    "object-src 'none'"
)

DEFAULT_PERMISSIONS_POLICY = (
    'accelerometer=(), camera=(), geolocation=(), gyroscope=(), '
    'magnetometer=(), microphone=(), payment=(), usb=()'
)

API_CACHE_CONTROL = 'no-store, no-cache, must-revalidate, private'

# Paths that should get the looser docs-friendly CSP
_DOCS_PATH_PREFIXES = ('/api/swagger', '/api/redoc', '/api/schema')


class SecurityHeadersMiddleware:
    """Add banking-grade security headers to every response."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.csp = getattr(settings, 'SECURITY_CSP', DEFAULT_CSP)
        self.docs_csp = getattr(settings, 'SECURITY_CSP_DOCS', DOCS_CSP)
        self.permissions_policy = getattr(
            settings, 'SECURITY_PERMISSIONS_POLICY', DEFAULT_PERMISSIONS_POLICY,
        )
        self.hsts_max_age = getattr(
            settings, 'SECURE_HSTS_SECONDS', 31_536_000,  # 1 year
        )

    def __call__(self, request):
        response = self.get_response(request)

        # Use the docs CSP when the request is for Swagger / ReDoc /
        # schema URLs — those pages load Swagger UI from a CDN.
        path = request.path or ''
        csp = self.docs_csp if path.startswith(_DOCS_PATH_PREFIXES) else self.csp

        response.setdefault('Content-Security-Policy', csp)
        response.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.setdefault('Permissions-Policy', self.permissions_policy)
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('X-Frame-Options', 'DENY')
        response.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
        response.setdefault('Cross-Origin-Resource-Policy', 'same-site')

        # HSTS only over HTTPS; in local dev we stay plain.
        if request.is_secure():
            response.setdefault(
                'Strict-Transport-Security',
                f'max-age={self.hsts_max_age}; includeSubDomains; preload',
            )

        # Prevent account/transaction JSON from being cached by shared
        # proxies. Skip static/admin assets and docs (they benefit from
        # caching and don't carry PII).
        content_type = response.get('Content-Type', '')
        if (
            path.startswith('/api/')
            and not path.startswith(_DOCS_PATH_PREFIXES)
            and 'application/json' in content_type
        ):
            response.setdefault('Cache-Control', API_CACHE_CONTROL)
            response.setdefault('Pragma', 'no-cache')

        return response
