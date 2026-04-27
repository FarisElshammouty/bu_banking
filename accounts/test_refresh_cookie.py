"""
Tests for the httpOnly refresh-cookie auth flow.

These cover the security-critical bits of moving the refresh token off
JavaScript:

  * Login sets a Secure, httpOnly, SameSite-restricted cookie.
  * /auth/refresh/ accepts the token from the cookie alone (no body).
  * Logout blacklists AND clears the cookie.
  * The cookie is path-scoped so it isn't attached to non-auth endpoints.
"""
from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    # The login endpoint is rate-limited; bleed-through from other tests
    # can otherwise cause spurious 429s here.
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def user(db):
    return User.objects.create_user(
        email='cookieuser@example.com',
        username='cookieuser',
        password='CookiePass123!',
        first_name='Cookie',
        last_name='User',
        role=User.Role.CUSTOMER,
    )


def _login(client, email='cookieuser@example.com', password='CookiePass123!'):
    return client.post(
        '/api/v1/auth/login/',
        {'email': email, 'password': password},
        format='json',
    )


class TestLoginSetsRefreshCookie:
    def test_cookie_present_on_successful_login(self, api_client, user):
        response = _login(api_client)
        assert response.status_code == 200

        cookie_name = settings.REFRESH_COOKIE_NAME
        assert cookie_name in response.cookies, \
            f'Expected {cookie_name} cookie on login response.'

    def test_cookie_value_matches_body_refresh(self, api_client, user):
        response = _login(api_client)
        assert response.status_code == 200
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert cookie.value == response.data['refresh']

    def test_cookie_is_httponly(self, api_client, user):
        response = _login(api_client)
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        # Morsel sets 'httponly' as truthy when the flag is on.
        assert cookie['httponly'], 'Refresh cookie must be httpOnly to defend against XSS.'

    def test_cookie_is_path_scoped_to_auth(self, api_client, user):
        response = _login(api_client)
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert cookie['path'] == '/api/v1/auth/'

    def test_cookie_samesite_attribute_set(self, api_client, user):
        response = _login(api_client)
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        # Either Lax (DEBUG) or Strict (prod) — never empty.
        assert cookie['samesite'] in ('Lax', 'Strict')

    def test_cookie_max_age_matches_refresh_lifetime(self, api_client, user):
        response = _login(api_client)
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        expected = int(settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds())
        assert int(cookie['max-age']) == expected

    def test_no_cookie_on_failed_login(self, api_client, user):
        response = _login(api_client, password='WrongPass!')
        assert response.status_code != 200
        assert settings.REFRESH_COOKIE_NAME not in response.cookies


class TestRefreshFromCookie:
    def test_refresh_succeeds_with_cookie_only(self, api_client, user):
        login_response = _login(api_client)
        # Sanity: the test client should now have the refresh cookie
        # auto-attached on subsequent requests to the same client.
        assert settings.REFRESH_COOKIE_NAME in api_client.cookies

        # POST with EMPTY body — the cookie is supposed to do the work.
        refresh_response = api_client.post('/api/v1/auth/refresh/', {}, format='json')
        assert refresh_response.status_code == 200, refresh_response.data
        assert 'access' in refresh_response.data

    def test_refresh_rotates_cookie(self, api_client, user):
        login_response = _login(api_client)
        original_refresh = login_response.data['refresh']

        refresh_response = api_client.post('/api/v1/auth/refresh/', {}, format='json')
        assert refresh_response.status_code == 200
        # ROTATE_REFRESH_TOKENS is on, so a new refresh comes back.
        new_refresh = refresh_response.data.get('refresh')
        assert new_refresh and new_refresh != original_refresh
        # Cookie was rotated alongside the body.
        assert refresh_response.cookies[settings.REFRESH_COOKIE_NAME].value == new_refresh

    def test_refresh_still_accepts_body_token(self, api_client, user):
        """Backward-compat: older clients post {refresh: "..."}."""
        login_response = _login(api_client)
        refresh_token = login_response.data['refresh']

        # Use a fresh client (no cookie attached) to prove the body path
        # still works on its own.
        bare_client = APIClient()
        response = bare_client.post(
            '/api/v1/auth/refresh/',
            {'refresh': refresh_token},
            format='json',
        )
        assert response.status_code == 200
        assert 'access' in response.data

    def test_refresh_fails_without_cookie_or_body(self, api_client, db):
        # No login first — no cookie, no body.
        response = api_client.post('/api/v1/auth/refresh/', {}, format='json')
        assert response.status_code in (400, 401)


class TestLogoutClearsCookie:
    def test_logout_clears_refresh_cookie(self, api_client, user):
        _login(api_client)
        assert settings.REFRESH_COOKIE_NAME in api_client.cookies

        # Authenticate the client for the logout call (logout requires auth).
        api_client.force_authenticate(user=user)
        response = api_client.post('/api/v1/auth/logout/', {}, format='json')
        assert response.status_code == 200

        # The Set-Cookie header on the logout response should clear the
        # cookie (Django emits an expiry in the past + empty value).
        cookie = response.cookies.get(settings.REFRESH_COOKIE_NAME)
        assert cookie is not None, 'Logout did not emit a clear-cookie header.'
        assert cookie.value == '', \
            'Logout cookie should have an empty value (clearing it).'

    def test_logout_blacklists_token(self, api_client, user):
        login_response = _login(api_client)
        refresh_token = login_response.data['refresh']

        api_client.force_authenticate(user=user)
        api_client.post('/api/v1/auth/logout/', {}, format='json')

        # Reusing the blacklisted refresh against a bare client should
        # fail — the token was added to the blacklist.
        bare_client = APIClient()
        replay = bare_client.post(
            '/api/v1/auth/refresh/',
            {'refresh': refresh_token},
            format='json',
        )
        assert replay.status_code in (400, 401)


class TestRegisterSetsRefreshCookie:
    def test_register_sets_cookie(self, api_client, db):
        response = api_client.post(
            '/api/v1/auth/register/',
            {
                'email': 'newcookie@example.com',
                'username': 'newcookie',
                'first_name': 'New',
                'last_name': 'Cookie',
                'password': 'BrandNewPass123!',
                'password_confirm': 'BrandNewPass123!',
            },
            format='json',
        )
        assert response.status_code == 201
        assert settings.REFRESH_COOKIE_NAME in response.cookies
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        assert cookie['httponly']
        assert cookie['path'] == '/api/v1/auth/'
