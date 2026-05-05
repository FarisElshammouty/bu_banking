"""
HTTP client for the local NFC terminal (bu_banking_terminal/local-terminal.py).

The terminal is a small Python daemon running on the same machine as
ChaseGuard — it owns the USB NFC reader via PC/SC. We can't drive PC/SC
from a browser, so the terminal is a hardware bridge: ChaseGuard's React
page calls Django, Django calls the terminal over loopback, the terminal
arms the reader and writes / reads NFC tags, then returns the result.

Endpoints we wrap:

    GET  /readers          — list connected PC/SC readers
    POST /reader  {index}  — pick which reader to use
    POST /program {bank_id, account_number, issuer_api_key, amount}
                           — registers the card on the payment network,
                             waits for a tap (≤30 s), writes NDEF text,
                             and returns the verified payload.
    POST /charge {amount, merchant_id}
                           — waits for a tap (≤30 s), reads the NDEF
                             payload, posts /api/authorize on the network.

The /program and /charge endpoints BLOCK while waiting for a tap, so we
use a long timeout. Django's runserver is multi-threaded so this won't
starve other requests.

Configuration (settings.LOCAL_TERMINAL_URL): defaults to the lab default
(http://127.0.0.1:47823). Override with the env var of the same name.
"""
from __future__ import annotations

import logging
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# /readers is a near-instant call. Pick a tight timeout so a hung daemon
# surfaces as an error fast rather than blocking the UI for ages.
_QUICK_TIMEOUT = 4
# /program and /charge wait up to TAP_TIMEOUT (30s by default in the
# terminal) for a card. Add a 5-s buffer for the network-side register
# step + response transport.
_TAP_TIMEOUT = 40


class TerminalError(Exception):
    """Local terminal call failed. ``status`` mirrors the HTTP status when known."""

    def __init__(self, message: str, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


def _base_url() -> str:
    return getattr(
        settings, 'LOCAL_TERMINAL_URL', 'http://127.0.0.1:47823',
    ).rstrip('/')


def _request(method: str, path: str, *, json_body: dict | None = None,
             timeout: int = _QUICK_TIMEOUT) -> dict:
    """Send a request to the local terminal, return parsed JSON."""
    url = f'{_base_url()}{path}'
    try:
        resp = requests.request(
            method, url,
            json=json_body,
            headers={'Accept': 'application/json'},
            timeout=timeout,
        )
    except requests.ConnectionError as exc:
        # The user hasn't started the terminal daemon. This is the most
        # common error in dev — surface a helpful message rather than a
        # generic stack trace.
        logger.info('local-terminal not reachable at %s: %s', url, exc)
        raise TerminalError(
            'NFC terminal is not running. Start it with '
            '`python local-terminal.py` in the bu_banking_terminal repo.',
            status=503,
        ) from exc
    except requests.Timeout as exc:
        # /program and /charge time out when no tap arrives within the
        # window. /readers etc. shouldn't ever time out — if they do
        # the daemon is wedged.
        logger.warning('local-terminal %s %s timed out', method, path)
        raise TerminalError(
            'NFC terminal did not respond in time. '
            'For tap operations, no card was tapped within the window.',
            status=408,
        ) from exc
    except requests.RequestException as exc:
        logger.warning('local-terminal %s %s failed: %s', method, path, exc)
        raise TerminalError(f'terminal error: {exc}', status=502) from exc

    if resp.status_code >= 400:
        try:
            body = resp.json()
        except ValueError:
            body = {'detail': resp.text[:500]}
        raise TerminalError(
            body.get('error') or f'terminal {resp.status_code}',
            status=resp.status_code,
            body=body,
        )

    try:
        return resp.json()
    except ValueError as exc:
        raise TerminalError(
            'terminal returned non-JSON', status=502,
            body={'raw': resp.text[:500]},
        ) from exc


def get_readers() -> dict:
    """Return ``{readers: [...], selected: int|None}`` from the daemon."""
    return _request('GET', '/readers')


def program_card(*, bank_id: str, account_number: str,
                 issuer_api_key: str, amount: float) -> dict:
    """Register the card on the network and write the NFC tag.

    Blocks for up to ~30 s while waiting for a tap. Returns the daemon's
    response, which includes ``verified`` (the actual payload read back
    from the tag after writing) and ``registration`` (the network's
    register-card response).
    """
    return _request(
        'POST', '/program',
        json_body={
            'bank_id': bank_id,
            'account_number': account_number,
            'issuer_api_key': issuer_api_key,
            'amount': amount,
        },
        timeout=_TAP_TIMEOUT,
    )


def charge_card(*, amount: float, merchant_id: str) -> dict:
    """Wait for a tap, then submit a charge to the network.

    Returns the daemon's response, which is ``{card, result}`` where
    ``result`` is the network's authorize response (auth code + balances,
    or a decline reason).
    """
    return _request(
        'POST', '/charge',
        json_body={'amount': amount, 'merchant_id': merchant_id},
        timeout=_TAP_TIMEOUT,
    )


def read_tag() -> dict:
    """Wait for a tap and return the card payload — no charge.

    Used by the customer-facing "Pay" flow: we need to verify the user
    tapped THEIR assigned card before authorising a charge against it.
    The terminal's /charge endpoint can't be used because it's hard-
    wired to the acquiring bank set at daemon startup — fine for
    self-charges, useless for cross-team payments.

    Returns ``{payload, bank_id, card_number}`` on success.
    """
    return _request('POST', '/read', timeout=_TAP_TIMEOUT)
