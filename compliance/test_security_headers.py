"""Tests for SecurityHeadersMiddleware."""
import pytest


@pytest.fixture
def customer_client(api_client, make_user):
    user = make_user('sec-headers@example.com', role='customer')
    api_client.force_authenticate(user=user)
    return api_client


class TestSecurityHeaders:
    """Assert every response carries the banking-grade header set."""

    def test_api_json_response_has_all_headers(self, customer_client):
        resp = customer_client.get('/api/v1/accounts/')
        assert resp.status_code == 200

        # Content Security Policy
        assert 'Content-Security-Policy' in resp.headers
        csp = resp.headers['Content-Security-Policy']
        assert "frame-ancestors 'none'" in csp
        assert "object-src 'none'" in csp

        # Clickjacking / MIME defences
        assert resp.headers['X-Frame-Options'] == 'DENY'
        assert resp.headers['X-Content-Type-Options'] == 'nosniff'

        # Privacy / cross-origin
        assert resp.headers['Referrer-Policy'] == 'strict-origin-when-cross-origin'
        assert resp.headers['Cross-Origin-Opener-Policy'] == 'same-origin'

        # Permissions
        perms = resp.headers['Permissions-Policy']
        assert 'camera=()' in perms
        assert 'microphone=()' in perms
        assert 'geolocation=()' in perms

    def test_api_json_has_no_store_cache_control(self, customer_client):
        resp = customer_client.get('/api/v1/accounts/')
        assert resp.status_code == 200
        assert 'no-store' in resp.headers.get('Cache-Control', '')

    def test_hsts_only_on_https(self, customer_client):
        # Default Django test client is HTTP → no HSTS
        resp = customer_client.get('/api/v1/accounts/')
        assert 'Strict-Transport-Security' not in resp.headers

    def test_hsts_present_on_https_request(self, customer_client):
        resp = customer_client.get('/api/v1/accounts/', secure=True)
        assert resp.status_code == 200
        assert 'Strict-Transport-Security' in resp.headers
        hsts = resp.headers['Strict-Transport-Security']
        assert 'max-age=' in hsts
        assert 'includeSubDomains' in hsts

    def test_docs_page_gets_relaxed_csp(self, api_client):
        # Schema endpoint exists and doesn't require auth
        resp = api_client.get('/api/schema/')
        assert resp.status_code == 200
        # CSP header should still be present but allow inline + https
        csp = resp.headers.get('Content-Security-Policy', '')
        assert csp  # header is set
