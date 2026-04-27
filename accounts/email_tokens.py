"""
Helpers for issuing and validating EmailToken instances.

Design notes
------------
* Tokens are 32 random bytes (256 bits) URL-safe-encoded — well above the
  ~96-bit threshold considered brute-force-safe for short-lived secrets.
* Only the SHA-256 hash is persisted. The raw token leaves this process
  exactly once, in the email body.
* Default TTLs are deliberately short:
    - password reset: 1 hour (you should be doing it immediately after
      asking; longer windows mostly help attackers who get into a stale
      mailbox)
    - email verification: 24 hours (people legitimately verify hours
      after signing up)
* `consume_token` is atomic — `select_for_update()` prevents the
  classic race where two parallel POSTs to /confirm/ both succeed
  with the same token.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Optional

from django.db import transaction
from django.utils import timezone

from .models import EmailToken, User


# How many bytes of entropy in the raw token (32 = 256 bits).
TOKEN_BYTES = 32

DEFAULT_TTL = {
    EmailToken.Purpose.PASSWORD_RESET: timedelta(hours=1),
    EmailToken.Purpose.EMAIL_VERIFY: timedelta(hours=24),
}


def hash_token(raw: str) -> str:
    """SHA-256 of the raw token, hex-encoded — what we store in the DB."""
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _generate_raw() -> str:
    """Generate a cryptographically-random URL-safe token."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def issue_token(
    *,
    user: User,
    purpose: str,
    ttl: Optional[timedelta] = None,
    requested_ip: Optional[str] = None,
) -> tuple[EmailToken, str]:
    """
    Create a new token and return ``(record, raw_token)``.

    The raw token is only available from this return value — once the
    function returns, it exists nowhere except in the caller's email
    template (and shortly, in the user's inbox).

    Any unconsumed tokens of the same purpose for this user are
    invalidated to keep "one outstanding link at a time" semantics —
    this means clicking on an old reset email after requesting a new
    one will fail, which matches user mental models and limits replay
    windows.
    """
    if ttl is None:
        ttl = DEFAULT_TTL.get(purpose, timedelta(hours=1))

    # Invalidate older outstanding tokens of the same purpose. We mark
    # them consumed (rather than delete) so audit history is preserved.
    EmailToken.objects.filter(
        user=user, purpose=purpose, consumed_at__isnull=True,
    ).update(consumed_at=timezone.now())

    raw = _generate_raw()
    record = EmailToken.objects.create(
        user=user,
        purpose=purpose,
        token_hash=hash_token(raw),
        expires_at=timezone.now() + ttl,
        requested_ip=requested_ip,
    )
    return record, raw


def validate_token(*, raw: str, purpose: str) -> Optional[EmailToken]:
    """
    Look up a token by its raw value. Returns the EmailToken if
    valid (correct purpose, not expired, not already consumed),
    otherwise None.

    Does NOT consume the token — pair this with
    :func:`consume_token` once the user-facing action has completed.
    Splitting "validate" from "consume" lets the view first check
    "is this token good?" before asking for / validating a new
    password — a better UX than burning the token on a typo.
    """
    if not raw or not isinstance(raw, str):
        return None
    try:
        record = EmailToken.objects.select_related('user').get(
            token_hash=hash_token(raw),
            purpose=purpose,
        )
    except EmailToken.DoesNotExist:
        return None

    if record.consumed_at is not None:
        return None
    if record.expires_at <= timezone.now():
        return None
    return record


@transaction.atomic
def consume_token(*, raw: str, purpose: str) -> Optional[EmailToken]:
    """
    Mark a token as consumed in a single atomic step.

    Returns the consumed record (with `user` pre-fetched) on success,
    or None if the token was already invalid / consumed by a parallel
    request. Use the return value to gate the side effect (resetting
    a password / setting is_verified=True).
    """
    if not raw or not isinstance(raw, str):
        return None
    try:
        record = (
            EmailToken.objects
            .select_for_update()
            .select_related('user')
            .get(token_hash=hash_token(raw), purpose=purpose)
        )
    except EmailToken.DoesNotExist:
        return None

    if record.consumed_at is not None:
        return None
    if record.expires_at <= timezone.now():
        return None

    record.consumed_at = timezone.now()
    record.save(update_fields=['consumed_at'])
    return record
