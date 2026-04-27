"""Tests for the request-ID / correlation middleware."""
import pytest

from compliance.models import AuditLog
from compliance.request_id import (
    RequestIDMiddleware, _sanitise, get_request_id,
)


@pytest.fixture
def customer_client(api_client, make_user):
    user = make_user('rid@example.com', role='customer')
    api_client.force_authenticate(user=user)
    return api_client


class TestRequestIDMiddleware:
    def test_response_always_carries_x_request_id(self, customer_client):
        resp = customer_client.get('/api/v1/accounts/')
        assert resp.status_code == 200
        rid = resp.headers.get('X-Request-ID', '')
        assert rid
        assert len(rid) >= 16  # 16 bytes of entropy → 32 hex chars

    def test_caller_supplied_id_is_preserved(self, customer_client):
        resp = customer_client.get(
            '/api/v1/accounts/', HTTP_X_REQUEST_ID='trace-abc-123',
        )
        assert resp.headers['X-Request-ID'] == 'trace-abc-123'

    def test_correlation_id_header_also_accepted(self, customer_client):
        resp = customer_client.get(
            '/api/v1/accounts/', HTTP_X_CORRELATION_ID='corr-xyz',
        )
        assert resp.headers['X-Request-ID'] == 'corr-xyz'

    def test_audit_log_captures_request_id(self, customer_client):
        resp = customer_client.get(
            '/api/v1/accounts/', HTTP_X_REQUEST_ID='audit-trace-1',
        )
        assert resp.status_code == 200
        log = AuditLog.objects.filter(resource='/api/v1/accounts/').first()
        assert log is not None
        assert log.request_id == 'audit-trace-1'


class TestSanitise:
    """Untrusted IDs from the network must not break log parsers."""

    def test_empty_input_yields_fresh_id(self):
        out = _sanitise('')
        assert out and len(out) >= 16

    def test_strips_control_chars(self):
        out = _sanitise('abc\x00\x07def')
        assert out == 'abcdef'

    def test_strips_newlines_to_prevent_log_injection(self):
        out = _sanitise('safe\ninjected: malicious')
        assert '\n' not in out

    def test_caps_length(self):
        out = _sanitise('a' * 500)
        assert len(out) <= 64

    def test_unicode_garbage_falls_back(self):
        # Pure non-ASCII input becomes empty after sanitisation, then
        # we should mint a fresh ID rather than return ''.
        out = _sanitise('日本語')
        assert out
        assert all(ord(ch) < 128 for ch in out)


class TestThreadLocalCleanup:
    """The thread-local must not leak between requests on the same worker."""

    def test_local_is_cleared_after_request(self, customer_client):
        customer_client.get('/api/v1/accounts/')
        # Same thread, after the request finished — should be empty.
        assert get_request_id() == ''
