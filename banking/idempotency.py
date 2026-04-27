"""
Idempotency-Key support for mutating endpoints.

Why this exists
---------------
Mobile networks drop responses. Users hit "Send Transfer" twice. A flaky
proxy retries a POST. Without protection the customer gets debited twice
for the same intended transfer — and learns about it from a phone call
to the call centre, not from us.

The standard fix is the Stripe / Plaid / Adyen "Idempotency-Key" pattern:

  1. Client generates a fresh UUID (or any opaque token), sends it as
     `Idempotency-Key: <token>` on every retry of the same logical
     operation.
  2. Server hashes (user_id, scope, key) into a cache namespace and
     stores the request-body hash + the eventual response.
  3. On the next request:
       - same key + same body  → return the stored response verbatim
                                  (the user is none the wiser)
       - same key + diff body  → 422 Unprocessable Entity
                                  (developer error — they reused a key
                                  for two different things)
       - new key               → process normally
  4. Entries expire after TTL (default 24h — long enough that a user
     who lost connectivity for an hour can still safely retry, short
     enough that the cache stays small).

Per-user namespace stops one customer from poisoning another's idempotency
slot. We hash the body so an attacker can't replay a stale entry to
trigger an old transfer (the body hash wouldn't match the new request).

The decorator is opt-in: endpoints without it are unaffected, and clients
that don't send the header bypass the whole machinery — useful during
demos where you want to test rapid-fire requests without juggling UUIDs.
"""
from __future__ import annotations

import hashlib
import json
import logging
from functools import wraps
from typing import Any, Callable, Dict

from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)

# Header the client sends. We accept a few common spellings because
# different SDK conventions exist in the wild.
IDEMPOTENCY_HEADERS = ('Idempotency-Key', 'X-Idempotency-Key')

# Hard cap on the key length we'll trust — stops a malicious client
# from bloating Redis with 1MB "keys".
MAX_KEY_LENGTH = 128

# Default TTL — Stripe's is 24h, Adyen's is 7 days. We pick 24h as a
# pragmatic middle ground for a banking app (a user who really wants to
# resend tomorrow can just generate a new key).
DEFAULT_TTL_SECONDS = 24 * 60 * 60


def _read_header(request) -> str:
    """Return the first non-empty value from any accepted header."""
    for header in IDEMPOTENCY_HEADERS:
        value = request.headers.get(header)
        if value:
            return value.strip()
    return ''


def _is_safe_key(key: str) -> bool:
    """Reject obviously malformed keys without bothering the cache."""
    if not key:
        return False
    if len(key) > MAX_KEY_LENGTH:
        return False
    # Printable ASCII only — keys are opaque tokens, not free text.
    return all(32 < ord(c) < 127 for c in key)


def _hash_body(body: bytes) -> str:
    """SHA-256 of the raw request body, hex-encoded."""
    return hashlib.sha256(body or b'').hexdigest()


def _cache_key(user_id: Any, scope: str, key: str) -> str:
    """
    Build a namespaced cache key.

    user_id is included so two different users can't accidentally
    collide (and so a leaked key from user A can't replay against
    user B's slot). scope separates "transfer" idempotency from any
    future "deposit" / "scheduled_payment" idempotency.
    """
    raw = f'idem:{scope}:{user_id}:{key}'
    # Hash the whole thing so we don't leak the raw token into Redis
    # keys (which often end up in logs and dashboards).
    digest = hashlib.sha256(raw.encode('utf-8')).hexdigest()
    return f'idempotency:{scope}:{digest}'


def _serialise_response(response: Response) -> Dict[str, Any]:
    """
    Convert a DRF Response into something json-safe for the cache.

    We deliberately store only the status code + body. Headers are
    intentionally NOT replayed — things like Set-Cookie or X-Request-ID
    must reflect the *current* request, not the one we cached.
    """
    try:
        data = response.data
    except AttributeError:
        # An HttpResponse (not DRF Response) — fall back to raw bytes.
        data = response.content.decode('utf-8', errors='replace') \
            if hasattr(response, 'content') else None
    return {'status': int(response.status_code), 'data': data}


def _replay_response(payload: Dict[str, Any]) -> Response:
    """Rebuild a DRF Response from the cached payload."""
    response = Response(payload.get('data'), status=payload.get('status', 200))
    # Mark replayed responses so clients (and our own dashboards) can
    # tell a retry apart from a fresh execution.
    response['Idempotent-Replayed'] = 'true'
    return response


def idempotent_view(
    scope: str,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> Callable:
    """
    Decorator for APIView methods that need idempotency.

    Usage::

        class TransferView(APIView):
            @idempotent_view(scope='transfer')
            def post(self, request):
                ...

    If the request omits the header the wrapped view runs normally
    (idempotency is opt-in, not mandatory).
    """
    def decorator(view_func: Callable) -> Callable:
        @wraps(view_func)
        def wrapper(self, request, *args, **kwargs):
            key = _read_header(request)
            if not key:
                # Header absent — fall through, no caching.
                return view_func(self, request, *args, **kwargs)

            if not _is_safe_key(key):
                return Response(
                    {
                        'detail': (
                            'Idempotency-Key must be a printable ASCII '
                            f'token of at most {MAX_KEY_LENGTH} characters.'
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            user = getattr(request, 'user', None)
            user_id = getattr(user, 'pk', None) or 'anonymous'

            # request.body is the raw bytes — DRF parsers haven't run yet
            # at view-method time, but reading body before view dispatch
            # would consume the stream. Fortunately by the time the view
            # method executes, DRF has already parsed and cached the body.
            try:
                body = request.body
            except Exception:  # pragma: no cover — defensive
                body = b''
            body_hash = _hash_body(body)

            cache_key = _cache_key(user_id, scope, key)
            cached = cache.get(cache_key)

            if cached is not None:
                # Slot exists — same body means safe replay, different
                # body means the developer reused the key for a new
                # operation (which is a bug we want to surface loudly).
                if cached.get('body_hash') == body_hash:
                    logger.info(
                        'idempotency replay: scope=%s user=%s', scope, user_id,
                    )
                    return _replay_response(cached['response'])
                return Response(
                    {
                        'detail': (
                            'This Idempotency-Key was already used with a '
                            'different request body. Generate a new key for '
                            'a new operation.'
                        ),
                    },
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

            # First time we've seen this key — run the view, then cache
            # the result on success (4xx/5xx are NOT cached so the user
            # can retry after fixing whatever broke).
            response = view_func(self, request, *args, **kwargs)

            try:
                response_status = int(getattr(response, 'status_code', 0))
            except (TypeError, ValueError):
                response_status = 0

            if 200 <= response_status < 300:
                payload = {
                    'body_hash': body_hash,
                    'response': _serialise_response(response),
                }
                # set() with timeout in seconds — Django's cache API
                # handles the Redis TTL conversion for us.
                cache.set(cache_key, payload, timeout=ttl_seconds)

            return response
        return wrapper
    return decorator
