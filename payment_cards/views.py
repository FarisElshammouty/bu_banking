"""
Views over the external payment-card network and the local NFC terminal.

Three groups:

1. **Network state proxies** (``BankSummaryView``, ``CardsSummaryView``)
   forward GETs to the BU payment network's HTTPS API. Read-only.

2. **NFC bridge proxies** (``ReaderStatusView``, ``ProgramCardView``,
   ``ChargeCardView``) forward to the local NFC daemon (loopback :47823)
   so the browser can trigger card operations without opening a separate
   window. The daemon owns the USB NFC reader.

3. **Customer-linked card flows** (``IssueCardView``, ``MyCardsView``,
   ``SyncChargesView``) tie the network's anonymous cards to ChaseGuard
   customers — programming a card debits a specific account, and
   tap-to-pay charges feed back into the customer's "My Cards" view.

The X-API-Key sits on the server side only; the browser never sees it.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Sum
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiExample

from accounts.permissions import IsBankAdmin
from banking.models import BankAccount
from .client import (
    PaymentNetworkError, get_all_banks, get_bank, get_cards_summary,
    get_instructor_summary, get_network_events,
)
from .models import PaymentCard, PaymentCardCharge
from .services import (
    IssuanceError, PaymentError, annotate_charge, card_spending_summary,
    issue_card_to_customer, link_card_to_customer, open_dispute,
    pay_to_bank, resolve_dispute, sync_card_balances_from_network,
    sync_charges_from_network, unlink_card, update_card, velocity_dashboard,
)
from .terminal import (
    TerminalError, get_readers, program_card, charge_card, read_tag,
)

logger = logging.getLogger(__name__)
User = get_user_model()


def _proxy_error(exc: PaymentNetworkError | TerminalError) -> Response:
    """Map an upstream failure to a DRF response the frontend can act on."""
    status_code = exc.status or status.HTTP_502_BAD_GATEWAY
    payload = {
        'detail': str(exc),
        'upstream_status': exc.status,
    }
    if exc.body is not None:
        payload['upstream'] = exc.body
    return Response(payload, status=status_code)


# ── Network proxy views ────────────────────────────────────────────────


@extend_schema(
    tags=['Payment Cards'],
    summary='Get our bank record on the payment network',
    description=(
        'Returns the bank-level snapshot the payment network has for our '
        'team — most importantly the live ``balance`` figure, which '
        'decreases as charges land against any of our issued cards.'
    ),
    examples=[
        OpenApiExample(
            'Response',
            value={
                'id': '3583c89d-0c29-4e5e-9c5a-362b5d3fa498',
                'name': 'Team 5 Bank App',
                'balance': 100,
                'blocked': 0,
                'auto_approve': 1,
                'created_at': '2026-04-29 22:30:06',
            },
            response_only=True,
        ),
    ],
)
class BankSummaryView(APIView):
    """GET /api/v1/payment-cards/bank/ — proxies upstream /api/banks/me."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        try:
            data = get_bank()
        except PaymentNetworkError as exc:
            logger.warning('payment bank summary failed: %s', exc)
            return _proxy_error(exc)
        # Never echo the API key back to the browser, even if the upstream
        # endpoint happens to include it.
        data.pop('api_key', None)
        return Response(data)


@extend_schema(
    tags=['Payment Cards'],
    summary='List our issued cards + bank budget summary',
    description=(
        'Returns total budget, amount already issued across cards, '
        'remaining headroom, current spendable across live cards, and '
        'every individual card with its starting balance and current '
        'balance. Updated in real time by the payment network as charges '
        'are authorised at the terminal.'
    ),
    examples=[
        OpenApiExample(
            'Response',
            value={
                'bank_id': '3583c89d-0c29-4e5e-9c5a-362b5d3fa498',
                'bank_name': 'Team 5 Bank App',
                'total_budget': 100,
                'issued': 30,
                'remaining_to_issue': 70,
                'current_spendable': 23.50,
                'cards': [
                    {'card_number': '0000000000000001',
                     'starting_balance': 10, 'balance': 7.50},
                ],
            },
            response_only=True,
        ),
    ],
)
class CardsSummaryView(APIView):
    """GET /api/v1/payment-cards/cards/ — proxies upstream /api/cards/me."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        try:
            data = get_cards_summary()
        except PaymentNetworkError as exc:
            logger.warning('payment cards summary failed: %s', exc)
            return _proxy_error(exc)
        return Response(data)


# ── Local-terminal proxy views (NFC reader bridge) ─────────────────────


@extend_schema(
    tags=['Payment Cards'],
    summary='Check NFC reader connection status',
    description=(
        'Returns the list of PC/SC readers the local terminal daemon can '
        'see, plus the index it currently has selected. If the daemon is '
        'not running, returns 503 with a hint to start it. The frontend '
        'uses this to disable card-operation buttons when no reader is '
        'connected.'
    ),
)
class ReaderStatusView(APIView):
    """GET /api/v1/payment-cards/reader/ — proxies terminal /readers."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        try:
            return Response(get_readers())
        except TerminalError as exc:
            return _proxy_error(exc)


@extend_schema(
    tags=['Payment Cards'],
    summary='Register + program a new NFC card',
    description=(
        'Asks the local terminal daemon to (1) register a new card on '
        'the payment network with the given £ amount, then (2) wait up '
        'to 30 s for a tap and write the bank_id|card_number payload to '
        'the tag. Bank ID and issuer API key come from server settings — '
        'the frontend only needs to pass ``account_number`` and '
        '``amount``.'
    ),
    examples=[
        OpenApiExample(
            'Request',
            value={'account_number': '0000000000000011', 'amount': 10},
            request_only=True,
        ),
    ],
)
class ProgramCardView(APIView):
    """POST /api/v1/payment-cards/program/ — proxies terminal /program."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    # Card number format — accept anywhere from 1-16 digits, the daemon
    # will zero-pad to 16. We validate here to fail fast before the slow
    # tap window opens.
    _ACCOUNT_RE = re.compile(r'^\d{1,16}$')

    def post(self, request):
        account_number = str(request.data.get('account_number') or '').strip()
        amount = request.data.get('amount')
        if not self._ACCOUNT_RE.match(account_number):
            return Response(
                {'detail': 'account_number must be 1-16 digits'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            amount_f = float(amount)
        except (TypeError, ValueError):
            return Response(
                {'detail': 'amount must be a number'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not 0 < amount_f <= 10:
            return Response(
                {'detail': 'amount must be between £0.01 and £10'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = program_card(
                bank_id=settings.PAYMENT_BANK_ID,
                account_number=account_number,
                issuer_api_key=settings.PAYMENT_API_KEY,
                amount=amount_f,
            )
        except TerminalError as exc:
            logger.warning('program card failed: %s', exc)
            return _proxy_error(exc)
        return Response(result)


@extend_schema(
    tags=['Payment Cards'],
    summary='Take a payment by tapping a programmed card',
    description=(
        'Asks the local terminal daemon to wait up to 30 s for a tap, '
        'read the NDEF payload, and POST a charge to the payment '
        'network. The terminal uses ``ACQUIRER_API_KEY`` (set when the '
        'daemon starts) for the network call, so the browser never sees '
        'either credential.'
    ),
    examples=[
        OpenApiExample(
            'Request',
            value={'amount': 2.5, 'merchant_id': 'ChaseGuard'},
            request_only=True,
        ),
    ],
)
class ChargeCardView(APIView):
    """POST /api/v1/payment-cards/charge/ — proxies terminal /charge."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request):
        amount = request.data.get('amount')
        merchant_id = (request.data.get('merchant_id') or 'ChaseGuard').strip()
        try:
            amount_f = float(amount)
        except (TypeError, ValueError):
            return Response(
                {'detail': 'amount must be a number'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if amount_f <= 0:
            return Response(
                {'detail': 'amount must be positive'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = charge_card(amount=amount_f, merchant_id=merchant_id)
        except TerminalError as exc:
            logger.warning('charge card failed: %s', exc)
            return _proxy_error(exc)
        return Response(result)


# ── Customer-linked card flows ─────────────────────────────────────────


def _serialize_card(card: PaymentCard, *, include_charges: bool = False) -> dict:
    """Shape a PaymentCard for the frontend.

    The live ``balance`` lives on the network — callers that need it
    should hit ``/cards/`` for the bank-wide summary and join client-side.
    Here we focus on the local relational fields.
    """
    out = {
        'id': str(card.id),
        'card_number': card.card_number,
        'last4': card.card_number[-4:],
        'starting_balance': str(card.starting_balance),
        'cardholder': None,
        'linked_account': None,
        'nickname': card.nickname,
        'status': card.status,
        'issued_at': card.issued_at.isoformat() if card.issued_at else None,
        'network_balance': (
            str(card.network_balance) if card.network_balance is not None else None
        ),
    }
    if card.cardholder_id:
        out['cardholder'] = {
            'id': str(card.cardholder.id),
            'name': card.cardholder.get_full_name() or card.cardholder.email,
            'email': card.cardholder.email,
        }
    if card.linked_account_id:
        out['linked_account'] = {
            'id': str(card.linked_account.id),
            'account_number': card.linked_account.account_number,
            'account_type': card.linked_account.account_type,
        }
    if include_charges:
        out['charges'] = [
            {
                'id': str(ch.id),
                'amount': str(ch.amount),
                'currency': ch.currency,
                'merchant_id': ch.merchant_id,
                'auth_code': ch.auth_code,
                'occurred_at': ch.occurred_at.isoformat() if ch.occurred_at else None,
            }
            for ch in card.charges.all()[:20]
        ]
    return out


@extend_schema(
    tags=['Payment Cards'],
    summary='Issue a payment card to a customer',
    description=(
        'Atomically: register the next card number on the network, wait '
        'for the operator to tap a blank tag (~30 s), write the NDEF '
        'payload, debit the chosen customer account by the load amount, '
        'create a PaymentCard linked to the cardholder, and book a '
        'Transaction in the main ledger ("Card load · ****NNNN"). The '
        'card balance lives on the network from this point; subsequent '
        'merchant charges drain the card and are mirrored into the '
        'customer feed by the periodic sync task.'
    ),
    examples=[
        OpenApiExample(
            'Request',
            value={
                'cardholder_id': '0f4c3fb1-...',
                'linked_account_id': '93765009-...',
                'amount': 10,
                'nickname': 'Daily spend',
            },
            request_only=True,
        ),
    ],
)
class IssueCardView(APIView):
    """POST /api/v1/payment-cards/issue/ — issue + link a card to a user."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request):
        cardholder_id = request.data.get('cardholder_id')
        linked_account_id = request.data.get('linked_account_id')
        amount = request.data.get('amount')
        nickname = (request.data.get('nickname') or '').strip()[:64]

        if not cardholder_id or not linked_account_id:
            return Response(
                {'detail': 'cardholder_id and linked_account_id are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            amount_d = Decimal(str(amount))
        except (TypeError, ValueError, ArithmeticError):
            return Response(
                {'detail': 'amount must be a number'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        cardholder = User.objects.filter(pk=cardholder_id).first()
        if cardholder is None:
            return Response(
                {'detail': 'cardholder not found'},
                status=status.HTTP_404_NOT_FOUND,
            )
        linked_account = (
            BankAccount.objects
            .filter(pk=linked_account_id)
            .select_related('owner')
            .first()
        )
        if linked_account is None:
            return Response(
                {'detail': 'linked_account not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            result = issue_card_to_customer(
                cardholder=cardholder,
                linked_account=linked_account,
                amount=amount_d,
                issued_by=request.user,
                nickname=nickname,
            )
        except IssuanceError as exc:
            return Response(
                {'detail': str(exc), 'recoverable': exc.recoverable},
                status=exc.status,
            )
        except TerminalError as exc:
            logger.warning('issue card terminal error: %s', exc)
            return _proxy_error(exc)

        return Response({
            'card': _serialize_card(result.card),
            'transaction': {
                'id': str(result.transaction.id),
                'reference': result.transaction.reference,
            },
            'network': result.network_payload,
        })


@extend_schema(
    tags=['Payment Cards'],
    summary='List the current user\'s payment cards (and recent charges)',
    description=(
        'Returns every PaymentCard linked to the authenticated user, with '
        'their last 20 tap-to-pay charges each. Live balances are not '
        'included — call ``GET /payment-cards/cards/`` (admin) or the '
        'public network endpoint for those.'
    ),
)
class MyCardsView(APIView):
    """GET /api/v1/payment-cards/my-cards/ — cards owned by the caller."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        # Refresh `network_balance` from upstream BEFORE serializing,
        # so the customer always sees the live figure — not whatever
        # the 60-second Celery sync last wrote. One HTTPS GET to
        # /api/cards/me covers every card on the network in a single
        # call, so this adds ~100–300 ms to the request and is worth
        # it for a balance the user expects to be accurate.
        #
        # Wrapped in a broad except because a network blip should
        # NEVER blank a logged-in customer's My Cards page — falling
        # back to the slightly-stale cached value is the right
        # graceful-degradation behaviour.
        try:
            sync_card_balances_from_network()
        except Exception:  # noqa: BLE001
            logger.warning(
                'live network_balance refresh failed, serving cached values',
                exc_info=True,
            )

        cards = (
            PaymentCard.objects
            .filter(cardholder=request.user)
            .select_related('cardholder', 'linked_account')
            .prefetch_related('charges')
        )
        data = [_serialize_card(c, include_charges=True) for c in cards]
        # Convenient summary so the dashboard widget can show one number
        total_starting = sum((Decimal(c['starting_balance']) for c in data), Decimal('0'))
        return Response({
            'count': len(data),
            'total_loaded': str(total_starting),
            'cards': data,
        })


@extend_schema(
    tags=['Payment Cards'],
    summary='Manually trigger a charge sync',
    description=(
        'Pulls fresh charges from the network into local '
        'PaymentCardCharge records. Normally runs automatically every '
        'minute via Celery; this admin endpoint is a "refresh now" hook.'
    ),
)
class SyncChargesView(APIView):
    """POST /api/v1/payment-cards/sync/ — manually run the charge sync."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request):
        try:
            result = sync_charges_from_network()
        except PaymentNetworkError as exc:
            logger.warning('manual sync failed: %s', exc)
            return _proxy_error(exc)
        return Response(result)


# ── Card-customer linking (no NFC needed) ──────────────────────────────


@extend_schema(
    tags=['Payment Cards'],
    summary='Link an already-programmed card to a customer',
    description=(
        'Records that ``card_id`` belongs to ``cardholder_id`` and is '
        'funded from ``linked_account_id``. Does NOT touch the NFC '
        'reader, debit any account, or hit the network — the physical '
        'tag is already programmed and the network already has the '
        'card. This is the "assignment" step we use to map our 10 '
        'pre-programmed cards onto our 10 customer accounts.'
    ),
)
class LinkCardView(APIView):
    """POST /api/v1/payment-cards/cards/<id>/link/ — assign card → customer."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request, card_id):
        card = PaymentCard.objects.filter(pk=card_id).first()
        if card is None:
            return Response({'detail': 'card not found'}, status=status.HTTP_404_NOT_FOUND)

        cardholder_id = request.data.get('cardholder_id')
        linked_account_id = request.data.get('linked_account_id')
        nickname = request.data.get('nickname')

        if not cardholder_id or not linked_account_id:
            return Response(
                {'detail': 'cardholder_id and linked_account_id are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cardholder = User.objects.filter(pk=cardholder_id).first()
        if cardholder is None:
            return Response({'detail': 'cardholder not found'}, status=status.HTTP_404_NOT_FOUND)
        linked_account = (
            BankAccount.objects.filter(pk=linked_account_id).select_related('owner').first()
        )
        if linked_account is None:
            return Response({'detail': 'linked_account not found'}, status=status.HTTP_404_NOT_FOUND)

        try:
            card = link_card_to_customer(
                card=card,
                cardholder=cardholder,
                linked_account=linked_account,
                issued_by=request.user,
                nickname=nickname,
            )
        except IssuanceError as exc:
            return Response({'detail': str(exc)}, status=exc.status)

        return Response(_serialize_card(card))


@extend_schema(
    tags=['Payment Cards'],
    summary='Unlink a card from its current cardholder',
)
class UnlinkCardView(APIView):
    """POST /api/v1/payment-cards/cards/<id>/unlink/ — detach card."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request, card_id):
        card = PaymentCard.objects.filter(pk=card_id).first()
        if card is None:
            return Response({'detail': 'card not found'}, status=status.HTTP_404_NOT_FOUND)
        card = unlink_card(card)
        return Response(_serialize_card(card))


@extend_schema(
    tags=['Payment Cards'],
    summary='Full card inventory — network state joined with local cardholders',
    description=(
        'Returns every card the network knows about, joined with the '
        'local PaymentCard record (cardholder, linked account, nickname, '
        'cached balance). Powers the admin "assign cards" panel on the '
        'Payment Cards page so each card row can show "owned by Alice" '
        'or "Unlinked" without the frontend having to merge two API '
        'responses by hand.'
    ),
)
class InventoryView(APIView):
    """GET /api/v1/payment-cards/inventory/ — admin inventory + ownership."""

    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        try:
            summary = get_cards_summary()
        except PaymentNetworkError as exc:
            return _proxy_error(exc)

        # Build a card_number → local row lookup once.
        local_by_number = {
            c.card_number: c
            for c in PaymentCard.objects
                .select_related('cardholder', 'linked_account')
                .all()
        }

        cards_out = []
        for net_card in summary.get('cards', []):
            number = net_card.get('card_number')
            local = local_by_number.get(number)
            entry = {
                'card_number': number,
                'starting_balance': str(net_card.get('starting_balance', '0')),
                'balance': str(net_card.get('balance', '0')),
                'created_at': net_card.get('created_at'),
                'local': _serialize_card(local) if local else None,
            }
            cards_out.append(entry)

        # Also expose the bank-level summary for the page header
        return Response({
            'bank_id': summary.get('bank_id'),
            'bank_name': summary.get('bank_name'),
            'total_budget': summary.get('total_budget'),
            'issued': summary.get('issued'),
            'remaining_to_issue': summary.get('remaining_to_issue'),
            'current_spendable': summary.get('current_spendable'),
            'cards': cards_out,
        })


# ── Network directory + cross-team payments ────────────────────────────


@extend_schema(
    tags=['Payment Cards'],
    summary='List every bank on the payment network',
    description=(
        'Returns the full directory of banks (every team, plus the '
        'instructor bank). Used to populate the customer "Pay" page '
        'and the admin Network Directory. Our own bank is filtered '
        'out by default; pass ?include_self=1 to keep it.'
    ),
)
class NetworkBanksView(APIView):
    """GET /api/v1/payment-cards/network/banks/"""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            banks = get_all_banks()
        except PaymentNetworkError as exc:
            return _proxy_error(exc)
        include_self = request.query_params.get('include_self') in {'1', 'true', 'yes'}
        own = settings.PAYMENT_BANK_ID
        out = []
        for b in banks:
            if not include_self and b.get('id') == own:
                continue
            out.append({
                'id': b.get('id'),
                'name': b.get('name'),
                'balance': b.get('balance'),
                'blocked': bool(b.get('blocked')),
                'auto_approve': bool(b.get('auto_approve')),
                'is_self': b.get('id') == own,
            })
        return Response({'banks': out, 'own_bank_id': own})


@extend_schema(
    tags=['Payment Cards'],
    summary='Pay another bank from the cardholder\'s linked card',
    description=(
        'Charges the cardholder\'s NFC card on the payment network and '
        'routes the funds to ``acquiring_bank_id`` (any other team\'s '
        'bank). The card balance drops by the amount; the destination '
        'bank\'s balance ticks up. No NFC tap required — this happens '
        'in-app via /api/authorize.\n\n'
        'Permissions: cardholder must own the card.'
    ),
    examples=[
        OpenApiExample(
            'Request',
            value={
                'card_id': '...',
                'acquiring_bank_id': 'a07daf9f-...',
                'amount': 2.50,
                'note': 'Coffee with Sarah',
            },
            request_only=True,
        ),
    ],
)
@extend_schema(
    tags=['Payment Cards'],
    summary='Recent payment-network events (server-broadcast)',
    description=(
        'Returns events recorded in the in-memory ring buffer since '
        'the timestamp passed in `?since=<ms>`. Used by the admin '
        'Network Directory\'s TransactionFlow component to fire pulse '
        'animations the moment any payment lands — without relying on '
        'client-side BroadcastChannel, which cannot cross browser '
        'contexts (incognito vs regular, different machines, etc.).\n\n'
        'Recommended polling cadence: 1 second. Each response also '
        'includes `server_now_ms` which the client should use as the '
        'next `since` cursor to avoid client-clock drift.'
    ),
)
class RecentEventsView(APIView):
    """GET /api/v1/payment-cards/recent-events/?since=<ms>"""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .event_log import get_since, server_now_ms
        try:
            since = int(request.query_params.get('since', 0))
        except (TypeError, ValueError):
            since = 0
        events = get_since(since)
        return Response({
            'server_now_ms': server_now_ms(),
            'count': len(events),
            'events': events,
        })


@extend_schema(
    tags=['Payment Cards'],
    summary='Network-wide event log (proxied) — every team\'s authorisations',
    description=(
        'Proxies the BU payment network\'s ``/api/recent-events`` feed, '
        'filtered to **authorised payments only** (skips bank/card '
        'registrations and other system events). Each event has both '
        'the issuing and acquiring bank IDs so the client can render '
        'a sender-→-receiver coin flight even for payments WE didn\'t '
        'initiate. Pass ``?after=<id>`` to advance the cursor past '
        'events the client has already rendered.\n\n'
        'Used by the admin Network Directory\'s TransactionFlow to '
        'show cross-team activity in real time without inferring '
        'pairings from balance deltas.'
    ),
)
class NetworkEventsView(APIView):
    """GET /api/v1/payment-cards/network-events/?after=<id>

    Returns ``{events: [...], cursor: <highest_id_seen>}`` so the
    client can pass ``cursor`` straight back as ``after`` next poll.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            after_id = int(request.query_params.get('after', 0))
        except (TypeError, ValueError):
            after_id = 0

        try:
            data = get_network_events(after_id)
        except PaymentNetworkError as exc:
            return _proxy_error(exc)

        raw = data.get('events', []) if isinstance(data, dict) else []

        # Filter to authorisation events that actually moved money.
        # ``status='declined'`` events still appear in the feed (they're
        # useful for audit) but shouldn't fire a pulse on the network
        # diagram — the money never actually moved.
        payments = []
        max_id = after_id
        for ev in raw:
            ev_id = ev.get('id') or 0
            if ev_id > max_id:
                max_id = ev_id
            if ev.get('type') != 'authorization.processed':
                continue
            payload = ev.get('payload') or {}
            if payload.get('status') != 'authorized':
                continue
            payments.append({
                'id': ev_id,
                'type': 'payment',
                'from_bank_id': payload.get('issuing_bank_id'),
                'to_bank_id': payload.get('acquiring_bank_id'),
                'amount': payload.get('amount'),
                'currency': payload.get('currency') or 'GBP',
                'merchant_id': payload.get('merchant_id'),
                'timestamp': ev.get('timestamp'),
            })

        return Response({
            'cursor': max_id,
            'count': len(payments),
            'events': payments,
        })


class PayView(APIView):
    """POST /api/v1/payment-cards/pay/ — customer pays another bank."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        card_id = request.data.get('card_id')
        acquiring_bank_id = request.data.get('acquiring_bank_id')
        amount = request.data.get('amount')
        note = (request.data.get('note') or '').strip()
        merchant_id = (request.data.get('merchant_id') or '').strip()

        if not card_id or not acquiring_bank_id or amount is None:
            return Response(
                {'detail': 'card_id, acquiring_bank_id and amount are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        card = (
            PaymentCard.objects
            .select_related('cardholder', 'linked_account')
            .filter(pk=card_id)
            .first()
        )
        if card is None:
            return Response({'detail': 'card not found'}, status=status.HTTP_404_NOT_FOUND)
        if card.cardholder_id != request.user.id and not (
            getattr(request.user, 'role', None) == 'admin' or request.user.is_superuser
        ):
            return Response(
                {'detail': 'You can only pay from your own cards.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if card.status != 'active':
            return Response(
                {'detail': 'This card is not active.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not merchant_id:
            # If the caller didn't pick a merchant label, fall back to the
            # destination bank's name so the receipt has something readable.
            try:
                banks = {b['id']: b['name'] for b in get_all_banks()}
                merchant_id = banks.get(acquiring_bank_id, 'External merchant')
            except PaymentNetworkError:
                merchant_id = 'External merchant'

        # Tap-to-pay verification: ask the local NFC terminal to read a
        # tag and confirm it matches the cardholder's assigned card.
        # Without this anyone with the customer's session could spend
        # any card on the network — by requiring a physical tap of the
        # SAME card we link the digital request to a physical action.
        # The tap step can be skipped explicitly via {require_tap: false}
        # so admins / scripts can still drive payments without a reader.
        require_tap = bool(request.data.get('require_tap', True))
        if require_tap:
            try:
                tag = read_tag()
            except TerminalError as exc:
                logger.warning('pay tap-read failed: %s', exc)
                return _proxy_error(exc)

            tapped_number = (tag.get('card_number') or '').strip().lstrip('0') or '0'
            expected_number = card.card_number.lstrip('0') or '0'
            if tapped_number != expected_number:
                return Response({
                    'detail': (
                        f'Wrong card. You tapped ····{(tag.get("card_number") or "")[-4:]} '
                        f'but your assigned card is ····{card.card_number[-4:]}. '
                        'Tap your own card to authorise the payment.'
                    ),
                    'tapped_card': tag.get('card_number'),
                    'expected_card': card.card_number,
                    'wrong_card': True,
                }, status=status.HTTP_400_BAD_REQUEST)

        try:
            result = pay_to_bank(
                card=card,
                acquiring_bank_id=acquiring_bank_id,
                amount=amount,
                merchant_id=merchant_id,
                note=note,
            )
        except PaymentError as exc:
            return Response(
                {'detail': str(exc), 'upstream': exc.body},
                status=exc.status,
            )

        # Broadcast the payment to anyone watching the Network
        # Directory's live transaction-flow visualisation. The buffer
        # is process-local, polled by /api/v1/payment-cards/recent-events/
        # so the broadcast works across browser-context boundaries
        # (incognito vs regular, different machines) where the
        # client-side BroadcastChannel can't reach.
        try:
            from .event_log import record_payment
            record_payment(
                from_bank_id=settings.PAYMENT_BANK_ID,
                to_bank_id=acquiring_bank_id,
                amount=result.get('amount') or amount,
            )
        except Exception:  # noqa: BLE001
            # Telemetry must never break the payment response
            logger.exception('Failed to record payment in event log')

        # Mirror this card payment into the customer's banking ledger
        # so it shows up in the unified Transaction History page along
        # with regular bank-to-bank transfers. The PaymentCardCharge
        # row (created inside pay_to_bank) is still the source of
        # truth for the card-side view; the Transaction row is the
        # ledger-side projection that the Transactions page queries.
        try:
            from banking.models import Transaction
            txn_amount = Decimal(str(result.get('amount') or amount))
            last4 = card.card_number[-4:] if card.card_number else '0000'
            description = f'{merchant_id} · ····{last4}' if note == '' else \
                          f'{merchant_id} · ····{last4} — {note}'
            Transaction.objects.create(
                transaction_type=Transaction.TransactionType.PAYMENT,
                sender_account=card.linked_account,
                receiver_account=None,
                amount=txn_amount,
                currency='GBP',
                status=Transaction.TransactionStatus.COMPLETED,
                description=description[:255],
                initiated_by=request.user,
            )
        except Exception:  # noqa: BLE001
            # Same rationale as above — never let a bookkeeping write
            # break the payment response. The PaymentCardCharge row
            # already exists at this point so the customer's money
            # has been correctly debited; only the ledger projection
            # might be missing for one row.
            logger.exception('Failed to mirror card payment into Transaction ledger')

        # Recompute budget thresholds — card payments count as spend
        # against the user's monthly budgets the same as transfers do.
        # Without this, a customer who maxes out their dining budget
        # via card taps never sees the BUDGET_WARNING / BUDGET_EXCEEDED
        # notification (only transfer + scheduled-payment paths used to
        # call this; card was the third money-movement path that
        # silently bypassed the check).
        try:
            from analytics.services import check_budget_alerts
            check_budget_alerts(request.user)
        except Exception:  # noqa: BLE001
            logger.exception('Budget-alert check failed for card payment')

        return Response({
            'authorization_code': result.get('authorization_code'),
            'response_code': result.get('response_code'),
            'amount': result.get('amount'),
            'card_number': card.card_number,
            'merchant_id': merchant_id,
            'acquiring_bank_id': acquiring_bank_id,
            'note': note,
        })


# ── Per-card detail & insights ─────────────────────────────────────────


def _serialize_charge(charge: PaymentCardCharge) -> dict:
    return {
        'id': str(charge.id),
        'network_tx_id': charge.network_tx_id,
        'amount': str(charge.amount),
        'currency': charge.currency,
        'merchant_id': charge.merchant_id,
        'acquiring_bank_id': charge.acquiring_bank_id or None,
        'response_code': charge.response_code,
        'auth_code': charge.auth_code,
        'occurred_at': charge.occurred_at.isoformat() if charge.occurred_at else None,
        'imported_at': charge.imported_at.isoformat() if charge.imported_at else None,
        'note': charge.note,
        'is_disputed': charge.is_disputed,
        'dispute_status': charge.dispute_status,
        'dispute_reason': charge.dispute_reason,
        'card_id': str(charge.card_id),
        'card_last4': charge.card.card_number[-4:] if charge.card_id else None,
    }


def _can_view_card(user, card):
    if getattr(user, 'role', None) == 'admin' or user.is_superuser:
        return True
    return card.cardholder_id == user.id


@extend_schema(
    tags=['Payment Cards'],
    summary='Card detail — full charge feed + spending insights',
)
class CardDetailView(APIView):
    """GET /api/v1/payment-cards/cards/<id>/"""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, card_id):
        # Same live-balance refresh as MyCardsView — see the comment
        # there for the full rationale. We refresh BEFORE the lookup
        # so `network_balance` on the row we read is fresh.
        try:
            sync_card_balances_from_network()
        except Exception:  # noqa: BLE001
            logger.warning(
                'live network_balance refresh failed for card detail; '
                'serving cached value',
                exc_info=True,
            )

        card = (
            PaymentCard.objects
            .select_related('cardholder', 'linked_account')
            .prefetch_related('charges')
            .filter(pk=card_id)
            .first()
        )
        if card is None:
            return Response({'detail': 'card not found'}, status=status.HTTP_404_NOT_FOUND)
        if not _can_view_card(request.user, card):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        return Response({
            'card': _serialize_card(card, include_charges=False),
            'charges': [_serialize_charge(c) for c in card.charges.all()[:200]],
            'insights': card_spending_summary(card),
        })


@extend_schema(
    tags=['Payment Cards'],
    summary='Patch a card (switch funding account or rename)',
)
class UpdateCardView(APIView):
    """PATCH /api/v1/payment-cards/cards/<id>/update/"""

    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, card_id):
        card = (
            PaymentCard.objects
            .select_related('cardholder', 'linked_account')
            .filter(pk=card_id)
            .first()
        )
        if card is None:
            return Response({'detail': 'card not found'}, status=status.HTTP_404_NOT_FOUND)
        if not _can_view_card(request.user, card):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        new_account = None
        if 'linked_account_id' in request.data:
            new_account = BankAccount.objects.filter(
                pk=request.data['linked_account_id'],
            ).first()
            if new_account is None:
                return Response(
                    {'detail': 'linked_account not found'},
                    status=status.HTTP_404_NOT_FOUND,
                )
        nickname = request.data.get('nickname')
        try:
            card = update_card(card, linked_account=new_account, nickname=nickname)
        except IssuanceError as exc:
            return Response({'detail': str(exc)}, status=exc.status)
        return Response(_serialize_card(card))


# ── Dispute + annotation ───────────────────────────────────────────────


@extend_schema(tags=['Payment Cards'], summary='Annotate a charge with a free-form note')
class AnnotateChargeView(APIView):
    """POST /api/v1/payment-cards/charges/<id>/note/"""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, charge_id):
        charge = (
            PaymentCardCharge.objects.select_related('card', 'card__cardholder')
            .filter(pk=charge_id).first()
        )
        if charge is None:
            return Response({'detail': 'charge not found'}, status=status.HTTP_404_NOT_FOUND)
        if not _can_view_card(request.user, charge.card):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        annotate_charge(charge, note=request.data.get('note', ''))
        return Response(_serialize_charge(charge))


@extend_schema(tags=['Payment Cards'], summary='Open a dispute on a charge')
class DisputeChargeView(APIView):
    """POST /api/v1/payment-cards/charges/<id>/dispute/"""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, charge_id):
        charge = (
            PaymentCardCharge.objects.select_related('card', 'card__cardholder')
            .filter(pk=charge_id).first()
        )
        if charge is None:
            return Response({'detail': 'charge not found'}, status=status.HTTP_404_NOT_FOUND)
        if not _can_view_card(request.user, charge.card):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        open_dispute(charge, reason=request.data.get('reason', ''))
        return Response(_serialize_charge(charge))


@extend_schema(
    tags=['Payment Cards'],
    summary='Resolve a dispute (compliance/admin)',
)
class ResolveDisputeView(APIView):
    """POST /api/v1/payment-cards/charges/<id>/resolve-dispute/

    Body: ``{refunded: bool}``. No money actually moves (network has no
    refund endpoint), this just records the verdict.
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, charge_id):
        if not (
            getattr(request.user, 'role', None) in {'admin', 'compliance'}
            or request.user.is_superuser
        ):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        charge = PaymentCardCharge.objects.filter(pk=charge_id).first()
        if charge is None:
            return Response({'detail': 'charge not found'}, status=status.HTTP_404_NOT_FOUND)
        refunded = bool(request.data.get('refunded'))
        resolve_dispute(charge, refunded=refunded, by_user=request.user)
        return Response(_serialize_charge(charge))


@extend_schema(
    tags=['Payment Cards'],
    summary='Compliance velocity dashboard data',
)
class VelocityView(APIView):
    """GET /api/v1/payment-cards/velocity/?hours=24"""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not (
            getattr(request.user, 'role', None) in {'admin', 'compliance'}
            or request.user.is_superuser
        ):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        try:
            hours = int(request.query_params.get('hours', '24'))
        except ValueError:
            hours = 24
        hours = max(1, min(hours, 168))
        return Response(velocity_dashboard(hours=hours))


@extend_schema(
    tags=['Payment Cards'],
    summary='Disputes inbox (open + recently resolved)',
)
class DisputesInboxView(APIView):
    """GET /api/v1/payment-cards/disputes/"""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not (
            getattr(request.user, 'role', None) in {'admin', 'compliance'}
            or request.user.is_superuser
        ):
            return Response({'detail': 'forbidden'}, status=status.HTTP_403_FORBIDDEN)
        qs = (
            PaymentCardCharge.objects
            .exclude(dispute_status=PaymentCardCharge.DisputeStatus.NONE)
            .select_related('card', 'card__cardholder')
            .order_by('-disputed_at')[:200]
        )
        return Response({'disputes': [_serialize_charge(c) for c in qs]})


@extend_schema(
    tags=['Payment Cards'],
    summary='List the Instructor Bank\'s internal team sub-accounts',
    description=(
        'The Instructor Bank on the BU payment network maintains its '
        'own internal accounts — one per student team (Team1, Team2, '
        '…, TestTeam) plus a couple of test buckets. These aren\'t '
        'separate banks on the network (they have no UUID in '
        '/api/banks); they\'re routing destinations within the '
        'instructor\'s app.\n\n'
        'To send money to a specific team within the Instructor Bank, '
        'set ``acquiring_bank_id`` to the Instructor Bank\'s UUID and '
        '``merchant_id`` to the team\'s name (e.g. "Team5"). The '
        'instructor\'s app then routes the deposit to the matching '
        'internal account.\n\n'
        'This endpoint locates the Instructor Bank dynamically '
        '(matching on the literal name "Instructor Bank") so the '
        'client never has to hardcode the UUID.'
    ),
)
class InstructorTeamsView(APIView):
    """GET /api/v1/payment-cards/instructor-teams/

    Returns ``{instructor_bank_id, instructor_bank_name, teams}`` where
    teams is a list of ``{id, name, balance}`` records.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            banks = get_all_banks()
        except PaymentNetworkError as exc:
            return _proxy_error(exc)

        # Find the instructor bank by name. We could also detect it by
        # the unique ``auto_approve == 0`` flag, but matching on name is
        # more obvious to anyone reading this code later.
        instructor = next(
            (b for b in banks if (b.get('name') or '').lower() == 'instructor bank'),
            None,
        )
        if instructor is None:
            return Response({
                'instructor_bank_id': None,
                'instructor_bank_name': None,
                'teams': [],
            })

        try:
            summary = get_instructor_summary(instructor['id'])
        except PaymentNetworkError as exc:
            # Don't fail the whole call — the bank exists, the team
            # list just isn't available right now. Frontend can render
            # the bank in the dropdown without team-routing.
            logger.warning('instructor-summary fetch failed: %s', exc)
            return Response({
                'instructor_bank_id': instructor['id'],
                'instructor_bank_name': instructor['name'],
                'teams': [],
                'detail': 'Instructor team list temporarily unavailable.',
            })

        teams = (summary.get('data') or {}).get('accounts') or []
        # Round the upstream floats — they have noisy IEEE-754 tails
        # like 0.10000000000005116 that look ugly in the UI.
        cleaned = [
            {
                'id': t.get('id'),
                'name': t.get('name'),
                'balance': round(float(t.get('balance', 0) or 0), 2),
            }
            for t in teams if t.get('name')
        ]
        return Response({
            'instructor_bank_id': instructor['id'],
            'instructor_bank_name': instructor['name'],
            'teams': cleaned,
        })


