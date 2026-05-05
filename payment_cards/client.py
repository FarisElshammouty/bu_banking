"""
Thin HTTP client for the BU payment-card network (v2).

The network is the system of record for issued cards and their balances —
this bank does not store cards locally. We just proxy two GETs (`/api/banks/me`
and `/api/cards/me`) so the frontend can render bank-budget and per-card
state without exposing the X-API-Key to the browser.

Configuration (settings.PAYMENT_NETWORK_*):
    PAYMENT_NETWORK_URL   Base URL, default https://paymentsystem-cards-cf.pages.dev
    PAYMENT_BANK_ID       UUID of this team's bank
    PAYMENT_API_KEY       X-API-Key issued by the instructor

Errors are surfaced as PaymentNetworkError with the upstream HTTP status
attached so views can translate cleanly to DRF responses.
"""
from __future__ import annotations

import logging
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# The network is hosted on Cloudflare Pages — most round-trips are
# well under a second, but the edge can take 5-10s on a cold start
# or under load (especially during demo days when every team is
# hammering it simultaneously). We use a (connect, read) tuple so a
# slow read doesn't hold up new connection attempts.
#
# Was 8s flat — too tight for /authorize during peak demo traffic,
# customers got a "Read timed out" 502 mid-payment. 25s read leaves
# generous room and is still well below any reasonable user patience
# threshold for an explicit "Send" button.
_DEFAULT_TIMEOUT = (5, 25)


class PaymentNetworkError(Exception):
    """Upstream call failed. ``status`` mirrors the HTTP status when known."""

    def __init__(self, message: str, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


def _base_url() -> str:
    return getattr(
        settings,
        'PAYMENT_NETWORK_URL',
        'https://paymentsystem-cards-cf.pages.dev',
    ).rstrip('/')


def _api_key() -> str:
    key = getattr(settings, 'PAYMENT_API_KEY', '') or ''
    if not key:
        # Fail fast with a clear message instead of bubbling up a 401 from
        # the network — easier to diagnose during deploy.
        raise PaymentNetworkError(
            'PAYMENT_API_KEY is not configured', status=503,
        )
    return key


def _get(path: str) -> dict:
    """GET <base>/<path> with our X-API-Key, return parsed JSON."""
    url = f'{_base_url()}{path}'
    try:
        resp = requests.get(
            url,
            headers={'X-API-Key': _api_key(), 'Accept': 'application/json'},
            timeout=_DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        # Network blip / DNS / TLS error — surface as 502 so the frontend
        # knows to retry rather than treating it as auth failure.
        logger.warning('payment-network GET %s failed: %s', path, exc)
        raise PaymentNetworkError(f'network error: {exc}', status=502) from exc

    if resp.status_code >= 400:
        # Try to extract upstream error body — useful for "Bank is blocked"
        # and similar messages the instructor controls.
        try:
            body = resp.json()
        except ValueError:
            body = {'detail': resp.text[:500]}
        raise PaymentNetworkError(
            f'upstream {resp.status_code}', status=resp.status_code, body=body,
        )

    try:
        return resp.json()
    except ValueError as exc:
        raise PaymentNetworkError(
            'upstream returned non-JSON', status=502, body={'raw': resp.text[:500]},
        ) from exc


def get_bank() -> dict:
    """Fetch our bank record. Includes top-level ``balance`` (network-side)."""
    return _get('/api/banks/me')


def get_cards_summary() -> dict:
    """Fetch the bank's full card inventory + budget summary.

    Shape:
        {
          "bank_id": "...",
          "bank_name": "...",
          "total_budget": 100,
          "issued": 30,
          "remaining_to_issue": 70,
          "current_spendable": 23.50,
          "cards": [{"card_number": "...", "starting_balance": 10, "balance": 7.5}, ...]
        }
    """
    return _get('/api/cards/me')


def get_instructor_summary(instructor_bank_id: str) -> dict:
    """Fetch the instructor bank's internal team accounts.

    The instructor bank exposes its own sub-accounts (one per student
    team: Team1, Team2, …, TestTeam) via the network's admin proxy
    endpoint. The network in turn proxies through to the instructor's
    bank app at ``bu-banking-cf.pages.dev/api/payments/callback/
    accounts-summary``. We expose this so customers can target a
    specific team when paying — the Pay flow sets ``merchant_id`` to
    the team name and the instructor bank routes the deposit there.

    Returns the parsed JSON; team list is at ``data.accounts``.
    """
    return _get(f'/api/admin/instructor-summary?bank_id={instructor_bank_id}')


def get_all_banks() -> list[dict]:
    """Fetch every bank registered on the network.

    Used by the customer "Pay" page (pick any team to send money to)
    and by the admin network directory. The endpoint is public — even
    the API key isn't strictly required — but we send ours anyway for
    consistency.
    """
    data = _get('/api/banks')
    return data if isinstance(data, list) else []


def post_authorize(*, card_number: str, amount: float, merchant_id: str,
                   issuing_bank_id: str, acquiring_bank_id: str) -> dict:
    """POST /api/authorize directly (no NFC tap required).

    Used for in-app payments (the customer's "Pay" page) where they
    pick a target bank and amount and we charge their card without
    going through the local NFC terminal. The terminal flow uses the
    same network endpoint but reads the card payload from a tap.

    Returns the parsed network response. Caller is responsible for
    inspecting ``response_code`` (00 = approved, 14 = unknown card,
    51 = insufficient funds, etc.). Raises PaymentNetworkError on
    transport errors.
    """
    url = f'{_base_url()}/api/authorize'
    body = {
        'amount': amount,
        'card_number': card_number,
        'merchant_id': merchant_id,
        'issuing_bank_id': issuing_bank_id,
        'acquiring_bank_id': acquiring_bank_id,
    }
    headers = {'X-API-Key': _api_key(), 'Accept': 'application/json'}

    # Retry once on a *timeout* — the request might have made it to
    # the network but the response got dropped, OR the upstream is
    # cold-starting. A second attempt almost always succeeds. We do
    # NOT retry on connection errors / 5xx because those can succeed
    # silently and a retry would risk a duplicate charge.
    last_exc = None
    for attempt in (1, 2):
        try:
            resp = requests.post(url, json=body, headers=headers, timeout=_DEFAULT_TIMEOUT)
            break
        except requests.exceptions.Timeout as exc:
            last_exc = exc
            logger.warning(
                'payment-network POST /authorize timeout (attempt %s/2): %s',
                attempt, exc,
            )
            if attempt == 2:
                raise PaymentNetworkError(
                    'The payment network is responding slowly. Please try again in a moment.',
                    status=504,
                ) from exc
        except requests.RequestException as exc:
            logger.warning('payment-network POST /authorize failed: %s', exc)
            raise PaymentNetworkError(
                'Could not reach the payment network. Please try again.',
                status=502,
            ) from exc
    try:
        body = resp.json()
    except ValueError:
        body = {'detail': resp.text[:500]}
    if resp.status_code >= 400:
        raise PaymentNetworkError(
            f'authorize failed (HTTP {resp.status_code})',
            status=resp.status_code, body=body,
        )
    return body


def get_transactions() -> list[dict]:
    """Fetch every charge against our bank from the network.

    This is an undocumented v2 endpoint we discovered empirically — it
    returns the same shape as the public per-bank dashboard. Used by the
    charge-sync task to mirror tap activity into our PaymentCardCharge
    table.

    Each entry looks like:
        {
          "id": "42aa6c56-e3f2-4703-b899-853ccca229f6",
          "amount": 2.5,
          "currency": "USD",
          "status": "authorized",
          "card_number": "0000000000000001",
          "merchant_id": "Team5",
          "issuing_bank_id": "3583c89d-...",
          "acquiring_bank_id": "3583c89d-...",
          "authorization_code": "637830",
          ...
        }
    """
    data = _get('/api/transactions')
    # The endpoint sometimes wraps the array; accept both shapes.
    if isinstance(data, dict) and 'results' in data:
        return list(data['results'])
    if isinstance(data, list):
        return data
    return []


def get_network_events(after_id: int = 0) -> dict:
    """Fetch the network-wide event log from /api/recent-events.

    Each entry has shape::

        {
          "id": 123,
          "type": "authorization.processed",
          "payload": {
              "transaction_id": "...",
              "status": "authorized" | "declined",
              "amount": 2.5,
              "currency": "USD",
              "merchant_id": "Team5",
              "issuing_bank_id": "<uuid>",
              "acquiring_bank_id": "<uuid>",
              "response_code": "00",
              ...
          },
          "timestamp": "2026-05-01 17:40:32"
        }

    Other event types are also emitted (``bank.registered``,
    ``card.registered``, ``bank.auto_approve_on``, etc.) but the
    consumer (Network Directory's TransactionFlow) only cares about
    authorisation events, so callers should filter at the boundary.

    The ``after_id`` cursor causes the network to return only events
    with id strictly greater than the value, so a simple polling loop
    can advance the cursor and avoid re-processing.
    """
    path = '/api/recent-events'
    if after_id and after_id > 0:
        path = f'{path}?after={after_id}'
    data = _get(path)
    if isinstance(data, dict) and 'events' in data:
        return data
    return {'events': data if isinstance(data, list) else []}
