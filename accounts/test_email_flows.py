"""
Tests for the password-reset and email-verification flows.

We test at two levels:

* The token helpers (issue / validate / consume) — pure logic, no HTTP,
  catches off-by-one bugs and the consume race in isolation.
* The endpoints — proves URL routing, serializer validation, the
  always-202 enumeration defence, and that the email goes out.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from accounts.email_tokens import (
    consume_token,
    hash_token,
    issue_token,
    validate_token,
)
from accounts.models import EmailToken


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """The login/register throttles share Django's cache. Without
    flushing between tests, two reset POSTs in a row can trip the 5/min
    limit and we get 429s instead of the status code we're asserting on.
    """
    cache.clear()
    yield
    cache.clear()


# ──────────────────────────────────────────────
# Token helpers
# ──────────────────────────────────────────────

@pytest.mark.django_db
class TestIssueToken:

    def test_returns_record_and_raw(self, make_user):
        user = make_user('a@x.com')
        record, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        assert isinstance(raw, str) and len(raw) >= 40, (
            'Raw token must be long enough to be unguessable'
        )
        assert record.token_hash == hash_token(raw)
        assert record.user == user
        assert record.consumed_at is None

    def test_raw_token_is_not_persisted(self, make_user):
        # Belt-and-braces: the raw token must NEVER hit the database.
        user = make_user('a@x.com')
        _, raw = issue_token(user=user, purpose=EmailToken.Purpose.EMAIL_VERIFY)
        assert not EmailToken.objects.filter(token_hash=raw).exists()
        assert EmailToken.objects.filter(token_hash=hash_token(raw)).exists()

    def test_default_ttl_password_reset_is_one_hour(self, make_user):
        user = make_user('a@x.com')
        record, _ = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        delta = record.expires_at - timezone.now()
        # Allow a small margin for the test's wall-clock cost.
        assert timedelta(minutes=58) < delta <= timedelta(hours=1)

    def test_default_ttl_email_verify_is_24_hours(self, make_user):
        user = make_user('a@x.com')
        record, _ = issue_token(
            user=user, purpose=EmailToken.Purpose.EMAIL_VERIFY,
        )
        delta = record.expires_at - timezone.now()
        assert timedelta(hours=23, minutes=58) < delta <= timedelta(hours=24)

    def test_issuing_invalidates_previous_outstanding_token(self, make_user):
        user = make_user('a@x.com')
        _, raw_old = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        _, raw_new = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )

        # The old token is invalidated — clicking the old reset email
        # after requesting a new one must not work.
        assert validate_token(
            raw=raw_old, purpose=EmailToken.Purpose.PASSWORD_RESET,
        ) is None
        assert validate_token(
            raw=raw_new, purpose=EmailToken.Purpose.PASSWORD_RESET,
        ) is not None

    def test_issuing_does_not_invalidate_other_purposes(self, make_user):
        user = make_user('a@x.com')
        _, reset_raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        # Issuing a verify token must not nuke the reset token.
        issue_token(user=user, purpose=EmailToken.Purpose.EMAIL_VERIFY)
        assert validate_token(
            raw=reset_raw, purpose=EmailToken.Purpose.PASSWORD_RESET,
        ) is not None


@pytest.mark.django_db
class TestValidateAndConsume:

    def test_validate_returns_none_for_unknown_token(self, make_user):
        make_user('a@x.com')  # ensure DB has at least one user/token slot
        assert validate_token(
            raw='totally-bogus', purpose=EmailToken.Purpose.PASSWORD_RESET,
        ) is None

    def test_validate_returns_none_for_wrong_purpose(self, make_user):
        user = make_user('a@x.com')
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        assert validate_token(
            raw=raw, purpose=EmailToken.Purpose.EMAIL_VERIFY,
        ) is None

    def test_validate_returns_none_for_expired(self, make_user):
        user = make_user('a@x.com')
        record, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        # Backdate expiry
        record.expires_at = timezone.now() - timedelta(seconds=1)
        record.save(update_fields=['expires_at'])
        assert validate_token(
            raw=raw, purpose=EmailToken.Purpose.PASSWORD_RESET,
        ) is None

    def test_consume_marks_token_used(self, make_user):
        user = make_user('a@x.com')
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        consumed = consume_token(
            raw=raw, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        assert consumed is not None
        assert consumed.consumed_at is not None

    def test_consume_is_single_use(self, make_user):
        user = make_user('a@x.com')
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        first = consume_token(
            raw=raw, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        second = consume_token(
            raw=raw, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        assert first is not None
        assert second is None, 'Consuming twice must fail'

    def test_consume_handles_empty_input(self):
        assert consume_token(raw='', purpose=EmailToken.Purpose.PASSWORD_RESET) is None
        assert consume_token(raw=None, purpose=EmailToken.Purpose.PASSWORD_RESET) is None


# ──────────────────────────────────────────────
# /auth/password/reset/* endpoints
# ──────────────────────────────────────────────

@pytest.mark.django_db
class TestPasswordResetEndpoints:

    def test_request_returns_202_for_real_email(self, api_client, make_user):
        make_user('reset-me@example.com', password='OldPass123!')
        mail.outbox = []
        url = reverse('password_reset_request')
        r = api_client.post(url, {'email': 'reset-me@example.com'}, format='json')
        assert r.status_code == status.HTTP_202_ACCEPTED
        assert len(mail.outbox) == 1
        assert 'reset-me@example.com' in mail.outbox[0].to

    def test_request_returns_202_for_unknown_email(self, api_client):
        # Account-enumeration defence: response must look identical for
        # known and unknown emails.
        mail.outbox = []
        url = reverse('password_reset_request')
        r = api_client.post(url, {'email': 'nobody@example.com'}, format='json')
        assert r.status_code == status.HTTP_202_ACCEPTED
        assert len(mail.outbox) == 0, 'No email is sent for unknown addresses'

    def test_confirm_resets_password(self, api_client, make_user):
        user = make_user('alice@example.com', password='OldPass123!')
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )

        url = reverse('password_reset_confirm')
        r = api_client.post(url, {
            'token': raw,
            'new_password': 'BrandNewPass456!',
            'new_password_confirm': 'BrandNewPass456!',
        }, format='json')
        assert r.status_code == status.HTTP_200_OK

        user.refresh_from_db()
        assert user.check_password('BrandNewPass456!')
        assert not user.check_password('OldPass123!')

    def test_confirm_rejects_mismatched_passwords(self, api_client, make_user):
        user = make_user('alice@example.com', password='OldPass123!')
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        url = reverse('password_reset_confirm')
        r = api_client.post(url, {
            'token': raw,
            'new_password': 'NewPass456!',
            'new_password_confirm': 'DifferentPass789!',
        }, format='json')
        assert r.status_code == status.HTTP_400_BAD_REQUEST
        # The token must not have been consumed by the bad attempt.
        record = EmailToken.objects.get(token_hash=hash_token(raw))
        assert record.consumed_at is None, (
            'Consume must NOT happen until validation passes'
        )

    def test_confirm_rejects_invalid_token(self, api_client):
        url = reverse('password_reset_confirm')
        r = api_client.post(url, {
            'token': 'not-a-real-token',
            'new_password': 'NewPass456!',
            'new_password_confirm': 'NewPass456!',
        }, format='json')
        assert r.status_code == status.HTTP_400_BAD_REQUEST

    def test_confirm_rejects_expired_token(self, api_client, make_user):
        user = make_user('alice@example.com', password='OldPass123!')
        record, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        record.expires_at = timezone.now() - timedelta(seconds=1)
        record.save(update_fields=['expires_at'])

        url = reverse('password_reset_confirm')
        r = api_client.post(url, {
            'token': raw,
            'new_password': 'NewPass456!',
            'new_password_confirm': 'NewPass456!',
        }, format='json')
        assert r.status_code == status.HTTP_400_BAD_REQUEST

    def test_confirm_rejects_token_used_twice(self, api_client, make_user):
        user = make_user('alice@example.com', password='OldPass123!')
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.PASSWORD_RESET,
        )
        url = reverse('password_reset_confirm')
        body = {
            'token': raw,
            'new_password': 'NewPass456!',
            'new_password_confirm': 'NewPass456!',
        }
        r1 = api_client.post(url, body, format='json')
        r2 = api_client.post(url, body, format='json')
        assert r1.status_code == status.HTTP_200_OK
        assert r2.status_code == status.HTTP_400_BAD_REQUEST


# ──────────────────────────────────────────────
# /auth/email/verify/* endpoints
# ──────────────────────────────────────────────

@pytest.mark.django_db
class TestEmailVerificationEndpoints:

    def test_request_sends_verification_email(self, api_client, make_user):
        user = make_user('verify-me@example.com')
        api_client.force_authenticate(user=user)
        mail.outbox = []

        url = reverse('email_verify_request')
        r = api_client.post(url, {}, format='json')
        assert r.status_code == status.HTTP_202_ACCEPTED
        assert len(mail.outbox) == 1
        assert 'verify-me@example.com' in mail.outbox[0].to

    def test_request_no_op_if_already_verified(self, api_client, make_user):
        user = make_user('done@example.com')
        user.is_verified = True
        user.save(update_fields=['is_verified'])
        api_client.force_authenticate(user=user)
        mail.outbox = []

        url = reverse('email_verify_request')
        r = api_client.post(url, {}, format='json')
        assert r.status_code == status.HTTP_200_OK
        assert len(mail.outbox) == 0

    def test_request_requires_authentication(self, api_client):
        url = reverse('email_verify_request')
        r = api_client.post(url, {}, format='json')
        assert r.status_code in (
            status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN,
        )

    def test_confirm_marks_user_verified(self, api_client, make_user):
        user = make_user('to-verify@example.com')
        assert user.is_verified is False
        _, raw = issue_token(
            user=user, purpose=EmailToken.Purpose.EMAIL_VERIFY,
        )

        url = reverse('email_verify_confirm')
        r = api_client.post(url, {'token': raw}, format='json')
        assert r.status_code == status.HTTP_200_OK
        assert r.data['is_verified'] is True

        user.refresh_from_db()
        assert user.is_verified is True

    def test_confirm_rejects_bad_token(self, api_client):
        url = reverse('email_verify_confirm')
        r = api_client.post(url, {'token': 'nope'}, format='json')
        assert r.status_code == status.HTTP_400_BAD_REQUEST
