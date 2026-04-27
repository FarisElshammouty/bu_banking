"""
Tests for the Idempotency-Key decorator.

We test the decorator in isolation against a tiny dummy view rather
than firing real transfers, because:
  - we want to exercise edge cases (mismatched body, malformed key,
    cache TTL behaviour) without spinning up the whole banking stack
  - the decorator's contract is the same regardless of which view it
    wraps, so testing it once here covers every future @idempotent_view
    application

A separate end-to-end test in test_transfer_idempotency hits the real
TransferView once, to prove the decorator is wired up correctly.
"""
from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from banking.idempotency import (
    MAX_KEY_LENGTH,
    _cache_key,
    _hash_body,
    _is_safe_key,
    idempotent_view,
)


# ──────────────────────────────────────────────
# Pure-function helpers
# ──────────────────────────────────────────────

class TestKeyValidation:
    """The cheap up-front rejection that keeps junk out of the cache."""

    def test_rejects_empty_string(self):
        assert _is_safe_key('') is False

    def test_rejects_too_long(self):
        assert _is_safe_key('a' * (MAX_KEY_LENGTH + 1)) is False

    def test_accepts_typical_uuid(self):
        assert _is_safe_key('550e8400-e29b-41d4-a716-446655440000') is True

    def test_rejects_control_characters(self):
        assert _is_safe_key('foo\x00bar') is False

    def test_rejects_newlines(self):
        assert _is_safe_key('foo\nbar') is False

    def test_accepts_at_max_length(self):
        assert _is_safe_key('a' * MAX_KEY_LENGTH) is True


class TestCacheKeyGeneration:
    """Per-user namespace + hashing — not just for hygiene, for safety."""

    def test_same_inputs_produce_same_key(self):
        a = _cache_key(42, 'transfer', 'abc')
        b = _cache_key(42, 'transfer', 'abc')
        assert a == b

    def test_different_users_get_different_keys(self):
        a = _cache_key(1, 'transfer', 'shared-token')
        b = _cache_key(2, 'transfer', 'shared-token')
        assert a != b, 'users must not share idempotency slots'

    def test_different_scopes_get_different_keys(self):
        a = _cache_key(1, 'transfer', 'k')
        b = _cache_key(1, 'deposit', 'k')
        assert a != b

    def test_raw_token_not_in_cache_key(self):
        # Sensitive context: raw idempotency keys can end up in
        # support transcripts. Hashing means they don't leak into Redis.
        token = 'super-secret-token-123'
        key = _cache_key(1, 'transfer', token)
        assert token not in key


class TestBodyHash:
    def test_same_body_same_hash(self):
        assert _hash_body(b'{"a":1}') == _hash_body(b'{"a":1}')

    def test_different_body_different_hash(self):
        assert _hash_body(b'{"a":1}') != _hash_body(b'{"a":2}')

    def test_empty_body_is_stable(self):
        # We send empty bytes for GETs and similar — no crashes please.
        assert _hash_body(b'') == _hash_body(None)


# ──────────────────────────────────────────────
# Decorator behaviour
# ──────────────────────────────────────────────

@pytest.fixture
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def make_dummy_view():
    """Builds a tiny APIView whose POST returns a counter we control."""
    state = {'calls': 0, 'next_status': 201, 'next_payload': None}

    class DummyView(APIView):
        @idempotent_view(scope='test')
        def post(self, request):
            state['calls'] += 1
            payload = state['next_payload'] or {
                'call_number': state['calls'],
            }
            return Response(payload, status=state['next_status'])

    return DummyView, state


@pytest.fixture
def factory():
    return APIRequestFactory()


@pytest.fixture
def authed_user(make_user):
    return make_user('idem@example.com', role='customer')


def _post(view, factory, user, *, body, key=None, header_name='Idempotency-Key'):
    headers = {}
    if key is not None:
        # APIRequestFactory uses HTTP_ prefix for headers in Django's META
        # convention. The DRF wrapper exposes them through request.headers.
        headers[f'HTTP_{header_name.upper().replace("-", "_")}'] = key
    request = factory.post(
        '/dummy/', data=json.dumps(body),
        content_type='application/json', **headers,
    )
    if user is not None:
        force_authenticate(request, user=user)
    return view.as_view()(request)


@pytest.mark.django_db
class TestIdempotentDecorator:

    def test_no_header_calls_view_normally(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        r1 = _post(view, factory, authed_user, body={'a': 1})
        r2 = _post(view, factory, authed_user, body={'a': 1})
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert state['calls'] == 2, 'no header → no caching'

    def test_same_key_same_body_replays(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        key = 'fixed-key-1'
        r1 = _post(view, factory, authed_user, body={'a': 1}, key=key)
        r2 = _post(view, factory, authed_user, body={'a': 1}, key=key)
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert state['calls'] == 1, 'second request must not re-execute'
        assert r1.data == r2.data, 'replay must return original body'
        assert r2.headers.get('Idempotent-Replayed') == 'true'

    def test_replay_marker_absent_on_first_call(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        r1 = _post(view, factory, authed_user, body={'a': 1}, key='k')
        assert 'Idempotent-Replayed' not in r1.headers

    def test_same_key_different_body_returns_422(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        key = 'reused-bad'
        _post(view, factory, authed_user, body={'a': 1}, key=key)
        r2 = _post(view, factory, authed_user, body={'a': 2}, key=key)
        assert r2.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert 'Idempotency-Key' in r2.data['detail']

    def test_different_keys_run_independently(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        _post(view, factory, authed_user, body={'a': 1}, key='k1')
        _post(view, factory, authed_user, body={'a': 1}, key='k2')
        assert state['calls'] == 2

    def test_different_users_dont_share_slots(
        self, make_dummy_view, factory, make_user, clear_cache,
    ):
        view, state = make_dummy_view
        alice = make_user('a@x.com', role='customer')
        bob = make_user('b@x.com', role='customer')
        key = 'shared-token'

        r_alice = _post(view, factory, alice, body={'a': 1}, key=key)
        r_bob = _post(view, factory, bob, body={'a': 1}, key=key)

        assert state['calls'] == 2, (
            'Alice and Bob must not share an idempotency slot, '
            'even when using the same key string'
        )
        assert r_alice.data['call_number'] == 1
        assert r_bob.data['call_number'] == 2

    def test_failures_are_not_cached(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        state['next_status'] = 400
        state['next_payload'] = {'detail': 'bad'}

        key = 'errkey'
        r1 = _post(view, factory, authed_user, body={'a': 1}, key=key)
        assert r1.status_code == 400

        # Now flip the view to "success" and retry — it must run again
        # because the previous failure was not cached.
        state['next_status'] = 201
        state['next_payload'] = {'ok': True}
        r2 = _post(view, factory, authed_user, body={'a': 1}, key=key)
        assert r2.status_code == 201
        assert r2.data == {'ok': True}
        assert state['calls'] == 2

    def test_malformed_key_is_rejected(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        r = _post(
            view, factory, authed_user,
            body={'a': 1}, key='bad\x00key',
        )
        assert r.status_code == 400
        assert state['calls'] == 0, 'bad keys must not run the view'

    def test_alternate_header_name_x_idempotency_key(
        self, make_dummy_view, factory, authed_user, clear_cache,
    ):
        view, state = make_dummy_view
        r1 = _post(
            view, factory, authed_user,
            body={'a': 1}, key='alt-1', header_name='X-Idempotency-Key',
        )
        r2 = _post(
            view, factory, authed_user,
            body={'a': 1}, key='alt-1', header_name='X-Idempotency-Key',
        )
        assert state['calls'] == 1
        assert r1.data == r2.data
