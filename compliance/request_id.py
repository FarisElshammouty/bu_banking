"""
Correlation / request-ID middleware.

Every API request gets an ID (the caller may supply one via
``X-Request-ID`` or ``X-Correlation-ID``, otherwise we mint a fresh
ULID-like hex token). The ID is:

* attached to the request as ``request.request_id``,
* stored in a thread-local so log records can pick it up via the
  :class:`RequestIDFilter` below,
* echoed back on the response as ``X-Request-ID``,
* stamped on any :class:`compliance.models.AuditLog` rows the audit
  middleware writes downstream.

When a customer calls support with "my transfer failed at 14:07" the
support rep reads the ID off their screen (the frontend ErrorBoundary
shows it), pastes it into Grafana/Loki, and pulls every log line +
audit row for the whole request in one query.
"""
from __future__ import annotations

import logging
import secrets
import threading

_REQUEST_ID_MAX_LEN = 64
_REQUEST_ID_HEADERS = ('HTTP_X_REQUEST_ID', 'HTTP_X_CORRELATION_ID')

# Thread-local so log-record filters can see the current request's ID
# without every callsite having to thread it through explicitly.
_local = threading.local()


def get_request_id() -> str:
    """Return the current request's ID, or ``''`` outside a request."""
    return getattr(_local, 'request_id', '') or ''


def _new_request_id() -> str:
    # 16 bytes of entropy → 32 hex chars. Short enough to paste into a
    # support ticket, long enough to avoid collisions.
    return secrets.token_hex(16)


def _sanitise(value: str) -> str:
    """Accept a caller-supplied ID but defend against log-injection.

    Strip whitespace, drop anything that isn't printable-ASCII, and cap
    the length. If the caller sent garbage, fall back to a fresh ID.
    """
    value = (value or '').strip()
    if not value:
        return _new_request_id()
    cleaned = ''.join(ch for ch in value if 32 < ord(ch) < 127)
    cleaned = cleaned[:_REQUEST_ID_MAX_LEN]
    return cleaned or _new_request_id()


class RequestIDMiddleware:
    """Stamp an ID on every request + response."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = ''
        for header in _REQUEST_ID_HEADERS:
            raw = request.META.get(header)
            if raw:
                request_id = _sanitise(raw)
                break
        if not request_id:
            request_id = _new_request_id()

        request.request_id = request_id
        _local.request_id = request_id

        try:
            response = self.get_response(request)
        finally:
            # Don't leak the ID into threads that serve a later request.
            _local.request_id = ''

        # Echo the ID back so the client can log / display / forward it.
        response['X-Request-ID'] = request_id
        return response


class RequestIDFilter(logging.Filter):
    """Inject ``request_id`` into every log record.

    Wire into ``LOGGING`` so the formatter can reference
    ``%(request_id)s`` without every log call having to pass it
    explicitly.
    """

    def filter(self, record):  # noqa: A003 — logging API
        record.request_id = get_request_id() or '-'
        return True
