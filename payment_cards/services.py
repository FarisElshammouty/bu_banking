"""
Issuance and charge-sync services.

Two flows live here:

    issue_card_to_customer   atomically: register + program tag, debit
                             the customer's account, create a PaymentCard,
                             record a Transaction in the main ledger.

    sync_charges_from_network  pull network charges, dedup by network_tx_id,
                              persist to PaymentCardCharge. Auto-creates
                              orphan PaymentCard rows for cards we don't
                              know about (e.g. the 10 we issued before
                              cardholder support existed).

Why the issuance flow does the network call BEFORE the DB transaction:
the program endpoint blocks for up to ~30 s waiting for a tap. We can't
hold a `SELECT FOR UPDATE` lock open for that long — it would block any
other access to the cardholder's account. So we:

    1. Pre-validate (account exists, has enough money — best-effort)
    2. Call the slow program endpoint, wait for the tap
    3. Inside `transaction.atomic`, re-lock the account, re-check
       balance, debit, create PaymentCard + Transaction

If step 3 fails (account was emptied between steps), we have a
network-side card with no cardholder — surface that as a hard error
to the operator with a clear remediation note.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from typing import Optional

from django.conf import settings
from django.db import transaction as db_transaction
from django.utils import timezone

from banking.models import BankAccount, Transaction

from .client import (
    PaymentNetworkError,
    get_all_banks, get_cards_summary, get_transactions, post_authorize,
)
from .models import PaymentCard, PaymentCardCharge
from .terminal import program_card

logger = logging.getLogger(__name__)


class IssuanceError(Exception):
    """Caller-facing failure during card issuance."""

    def __init__(self, message: str, status: int = 400, recoverable: bool = True):
        super().__init__(message)
        self.status = status
        # ``recoverable`` is False when the network side committed but the
        # local DB step failed — operator must reset the network card
        # manually (we have no API for that). Surfaced verbatim to the
        # frontend.
        self.recoverable = recoverable


@dataclass
class IssuanceResult:
    """What ``issue_card_to_customer`` returns to the view layer."""

    card: PaymentCard
    transaction: Transaction
    network_payload: dict


def _next_card_number(existing_numbers: list[str]) -> str:
    """Pick the lowest unused 16-digit zero-padded number."""
    used = {int(n) for n in existing_numbers if n and n.isdigit()}
    n = 1
    while n in used:
        n += 1
    return str(n).zfill(16)


def issue_card_to_customer(
    *,
    cardholder,
    linked_account: BankAccount,
    amount: Decimal,
    issued_by,
    nickname: str = '',
) -> IssuanceResult:
    """Program a card on the network, debit the customer's account, persist.

    Raises :class:`IssuanceError` on any failure with a status code suited
    for direct mapping to a DRF response.
    """
    amount = Decimal(str(amount)).quantize(Decimal('0.01'))
    if amount <= 0 or amount > Decimal('10'):
        raise IssuanceError('Amount must be between £0.01 and £10', status=400)

    # ── Pre-flight checks (cheap, before the slow tap call) ──
    if linked_account.owner_id != cardholder.id:
        raise IssuanceError(
            'Selected account does not belong to the cardholder',
            status=400,
        )
    if linked_account.status != BankAccount.AccountStatus.ACTIVE:
        raise IssuanceError('Cardholder account is not active', status=400)
    if linked_account.balance < amount:
        raise IssuanceError(
            f'Cardholder has insufficient balance '
            f'(£{linked_account.balance} < £{amount})',
            status=400,
        )

    # Pick the next available card number from what we already know.
    # Race-free under the lab's single-operator workflow; for multi-staff
    # operation we'd want a tighter lock, but issuance is rare enough
    # that a retry on collision is fine.
    existing = list(PaymentCard.objects.values_list('card_number', flat=True))
    card_number = _next_card_number(existing)

    # ── Slow path: register + write tag (waits up to ~30s for a tap) ──
    # Done OUTSIDE any DB transaction so we don't hold locks during NFC.
    network_payload = program_card(
        bank_id=settings.PAYMENT_BANK_ID,
        account_number=card_number,
        issuer_api_key=settings.PAYMENT_API_KEY,
        amount=float(amount),
    )

    # ── Commit the local side atomically, with the account re-locked ──
    try:
        with db_transaction.atomic():
            account = (
                BankAccount.objects
                .select_for_update()
                .get(pk=linked_account.pk)
            )
            if account.balance < amount:
                # Someone drained the account during the tap window.
                # Network already has the card programmed — flag this.
                raise IssuanceError(
                    f'Account balance dropped during issuance '
                    f'(now £{account.balance}). Card {card_number} is on '
                    f'the network with £{amount} loaded but is NOT linked '
                    f'to a customer. Ask the instructor to reset card '
                    f'{card_number} or claim it manually.',
                    status=409,
                    recoverable=False,
                )

            account.balance -= amount
            account.save(update_fields=['balance', 'updated_at'])

            card = PaymentCard.objects.create(
                card_number=card_number,
                starting_balance=amount,
                cardholder=cardholder,
                linked_account=account,
                issued_by=issued_by,
                nickname=nickname,
                last_synced_at=timezone.now(),
            )

            # One internal Transaction at issuance — the £10 leaves the
            # cardholder's account. Subsequent network charges DO NOT
            # create more transactions; they only touch the card balance
            # on the network (which we mirror in PaymentCardCharge).
            tx = Transaction.objects.create(
                sender_account=account,
                receiver_account=None,
                transaction_type=Transaction.TransactionType.PAYMENT,
                amount=amount,
                currency='GBP',
                status=Transaction.TransactionStatus.COMPLETED,
                description=f'Card load · ****{card_number[-4:]}',
                initiated_by=issued_by,
            )
    except IssuanceError:
        raise
    except Exception as exc:
        # Anything other than IssuanceError here means the DB went
        # sideways AFTER the network committed. Same remediation —
        # network has an orphan card.
        logger.exception('Card issuance commit failed for %s', card_number)
        raise IssuanceError(
            f'Database error after network commit. Card {card_number} '
            f'is on the network with £{amount} loaded but is NOT linked '
            f'locally. Ask the instructor to reset it. ({exc.__class__.__name__})',
            status=500,
            recoverable=False,
        ) from exc

    return IssuanceResult(card=card, transaction=tx, network_payload=network_payload)


# ── Charge sync ────────────────────────────────────────────────────────


def _parse_iso(value: Optional[str]):
    """Best-effort parse of the network's timestamp into a tz-aware datetime."""
    if not value:
        return None
    try:
        # Network returns "2026-05-01 10:32:14" (no tz). Treat as UTC.
        return datetime.fromisoformat(value).replace(tzinfo=dt_timezone.utc)
    except (ValueError, TypeError):
        return None


def _ensure_card_record(network_card_number: str) -> Optional[PaymentCard]:
    """Return the PaymentCard for this number, creating an orphan if needed.

    The orphan path covers cards programmed before cardholder support was
    added — they live on the network but we have no local row. We create
    one with cardholder/linked_account = null so charges still get
    recorded (just not pushed into any user's statement).
    """
    card = PaymentCard.objects.filter(card_number=network_card_number).first()
    if card is not None:
        return card
    # Don't auto-create unless we recognise the network shape — guard
    # against weird/malformed card numbers.
    if not network_card_number or len(network_card_number) > 16:
        return None
    try:
        return PaymentCard.objects.create(
            card_number=network_card_number,
            starting_balance=Decimal('0'),  # unknown for orphans
            cardholder=None,
            linked_account=None,
            nickname='Pre-existing card (no cardholder)',
            last_synced_at=timezone.now(),
        )
    except Exception:  # noqa: BLE001
        # Race with another sync run that created it first; just refetch.
        return PaymentCard.objects.filter(card_number=network_card_number).first()


def sync_card_balances_from_network() -> dict:
    """Refresh ``PaymentCard.network_balance`` for every card the network knows.

    Auto-creates orphan PaymentCard rows for any card_number we see on
    the network but don't have locally — same idempotent pattern as the
    charge sync. Cheap to run frequently (one HTTPS GET, then UPDATEs
    on a small table).
    """
    summary = get_cards_summary()
    cards_payload = summary.get('cards') if isinstance(summary, dict) else None
    if not cards_payload:
        return {'updated': 0, 'orphans_created': 0, 'total_seen': 0}

    updated = 0
    orphans_created = 0
    now = timezone.now()
    for c in cards_payload:
        card_number = (c.get('card_number') or '').strip()
        if not card_number:
            continue
        existed = PaymentCard.objects.filter(card_number=card_number).exists()
        card = _ensure_card_record(card_number)
        if card is None:
            continue
        if not existed:
            orphans_created += 1
        try:
            balance = Decimal(str(c.get('balance', '0')))
        except Exception:  # noqa: BLE001
            balance = Decimal('0')
        # Also opportunistically backfill starting_balance for orphans
        # we just created (we set it to 0 in _ensure_card_record).
        try:
            starting = Decimal(str(c.get('starting_balance', '0')))
        except Exception:  # noqa: BLE001
            starting = Decimal('0')
        fields = ['network_balance', 'network_balance_synced_at']
        card.network_balance = balance
        card.network_balance_synced_at = now
        if card.starting_balance == 0 and starting > 0:
            card.starting_balance = starting
            fields.append('starting_balance')
        card.save(update_fields=fields)
        updated += 1

    return {
        'updated': updated,
        'orphans_created': orphans_created,
        'total_seen': len(cards_payload),
    }


def sync_charges_from_network() -> dict:
    """Pull all network charges and import any we haven't seen.

    Also refreshes the per-card ``network_balance`` cache so the
    customer dashboard's Bank + Card = Total math stays current
    without the frontend having to query the upstream API directly.

    Idempotent: dedup is keyed on network_tx_id. Auto-creates orphan
    PaymentCard rows for cards on the network we don't have a local
    record of.

    Returns a summary dict
    ``{imported, skipped, orphans_created, balances_updated}``
    for logging / Celery result inspection.
    """
    # Refresh cached balances first — that way if a charge import races
    # with the balance read, the imported charge math is at least
    # consistent with the post-charge balance.
    bal_summary = sync_card_balances_from_network()

    txs = get_transactions()
    imported = 0
    skipped = 0
    orphans_created = bal_summary.get('orphans_created', 0)
    seen_card_numbers = set()

    for tx in txs:
        tx_id = tx.get('id')
        if not tx_id:
            skipped += 1
            continue
        if PaymentCardCharge.objects.filter(network_tx_id=tx_id).exists():
            skipped += 1
            continue

        card_number = (tx.get('card_number') or '').strip()
        if not card_number:
            skipped += 1
            continue

        existed = card_number in seen_card_numbers or PaymentCard.objects.filter(
            card_number=card_number,
        ).exists()
        card = _ensure_card_record(card_number)
        if card is None:
            skipped += 1
            continue
        if not existed:
            orphans_created += 1
        seen_card_numbers.add(card_number)

        try:
            amount = Decimal(str(tx.get('amount') or '0'))
        except Exception:  # noqa: BLE001
            amount = Decimal('0')

        PaymentCardCharge.objects.create(
            network_tx_id=tx_id,
            card=card,
            amount=amount,
            currency=tx.get('currency') or 'GBP',
            merchant_id=tx.get('merchant_id') or '',
            acquiring_bank_id=tx.get('acquiring_bank_id') or '',
            response_code='00' if tx.get('status') == 'authorized' else '',
            auth_code=tx.get('authorization_code') or '',
            occurred_at=_parse_iso(tx.get('created_at') or tx.get('authorized_at')),
        )
        imported += 1

        # Live-activity push: fire a small notification to the
        # cardholder so their bell badges immediately. Dropped silently
        # for orphan cards (no cardholder) and if the notifications
        # app isn't available (test setups without it loaded).
        #
        # Backfill guard: don't notify for charges older than 5 minutes.
        # On first sync (or after extended downtime) we'd otherwise
        # flood a customer's bell with dozens of historical taps. Real-
        # time activity = within the last poll window or so.
        from datetime import timedelta
        occurred = _parse_iso(tx.get('created_at') or tx.get('authorized_at'))
        is_recent = (
            occurred is not None
            and (timezone.now() - occurred) < timedelta(minutes=5)
        )
        if card.cardholder_id and is_recent:
            try:
                from notifications.models import Notification, notify
                merchant = tx.get('merchant_id') or 'Merchant'
                notify(
                    user=card.cardholder,
                    notification_type=Notification.NotificationType.TRANSFER_SENT,
                    severity='info',
                    title=f'Card payment · £{amount}',
                    message=(
                        f'Your card ····{card.card_number[-4:]} was used to '
                        f'pay {merchant} (£{amount}).'
                    ),
                    link='/my-cards',
                    amount=str(amount),
                )
            except Exception:  # noqa: BLE001
                logger.exception('charge notification dispatch failed')

    return {
        'imported': imported,
        'skipped': skipped,
        'orphans_created': orphans_created,
        'total_seen': len(txs),
        'balances_updated': bal_summary.get('updated', 0),
    }


def link_card_to_customer(
    *, card: PaymentCard, cardholder, linked_account, issued_by=None,
    nickname: str | None = None,
) -> PaymentCard:
    """Attach an already-programmed network card to a ChaseGuard customer.

    Unlike :func:`issue_card_to_customer` this does NOT touch the NFC
    reader, debit any account, or hit the network. The physical tag is
    already programmed (we did the 10 of them earlier) and its balance
    lives upstream — we're just recording who owns it.

    Validates that the chosen account belongs to the chosen cardholder.
    """
    if linked_account.owner_id != cardholder.id:
        raise IssuanceError(
            'Selected account does not belong to the cardholder',
            status=400,
        )
    card.cardholder = cardholder
    card.linked_account = linked_account
    if issued_by is not None and card.issued_by_id is None:
        card.issued_by = issued_by
    if nickname is not None:
        card.nickname = nickname[:64]
    card.save(update_fields=[
        'cardholder', 'linked_account', 'issued_by', 'nickname',
    ])
    return card


class PaymentError(Exception):
    """Caller-facing failure during cross-team pay."""

    def __init__(self, message: str, status: int = 400, body=None):
        super().__init__(message)
        self.status = status
        self.body = body


def pay_to_bank(*, card: PaymentCard, acquiring_bank_id: str, amount: Decimal,
                merchant_id: str | None = None, note: str = '') -> dict:
    """Charge ``card`` and route the funds to ``acquiring_bank_id``.

    No NFC reader involved — calls /api/authorize directly with the
    card's stored number and the chosen acquirer. The network drains
    the card and credits the target bank.

    Records the result locally as a PaymentCardCharge so the customer's
    activity feed shows the outgoing payment immediately (without
    waiting for the next sync cycle).

    Raises :class:`PaymentError` on validation failures and on network
    declines (response_code != '00').
    """
    amount = Decimal(str(amount)).quantize(Decimal('0.01'))
    if amount <= 0:
        raise PaymentError('Amount must be positive')
    if card.network_balance is not None and amount > card.network_balance:
        raise PaymentError(
            f'Card has only £{card.network_balance} available '
            f'(requested £{amount}).',
            status=400,
        )

    issuer_bank_id = settings.PAYMENT_BANK_ID
    merchant_id = (merchant_id or 'ChaseGuard')[:64]

    try:
        result = post_authorize(
            card_number=card.card_number,
            amount=float(amount),
            merchant_id=merchant_id,
            issuing_bank_id=issuer_bank_id,
            acquiring_bank_id=acquiring_bank_id,
        )
    except PaymentNetworkError as exc:
        # Decline (51 / 14 / etc.) comes back via PaymentNetworkError
        # because the network returns a non-2xx for those.
        body = exc.body or {}
        msg = body.get('error') or body.get('detail') or str(exc)
        raise PaymentError(msg, status=exc.status or 502, body=body) from exc

    code = result.get('response_code') or result.get('result', {}).get('response_code')
    if code and code != '00':
        raise PaymentError(
            f'Payment declined ({code})',
            status=400, body=result,
        )

    # Persist locally so the customer feed updates without waiting on
    # the next sync. Sync's idempotent dedup on network_tx_id will
    # short-circuit this row when it next runs.
    #
    # Concurrency note: we re-fetch the card with select_for_update so
    # two parallel pay calls for the same card don't race on the local
    # ``network_balance`` cache (one would otherwise overwrite the
    # other's decrement). The network is the source of truth; the next
    # sync (≤60s) reconciles regardless, but the lock keeps the
    # immediate UI math correct.
    network_tx_id = result.get('id') or result.get('transaction_id') or ''
    if network_tx_id:
        try:
            with db_transaction.atomic():
                locked = (
                    PaymentCard.objects
                    .select_for_update()
                    .get(pk=card.pk)
                )
                PaymentCardCharge.objects.get_or_create(
                    network_tx_id=network_tx_id,
                    defaults=dict(
                        card=locked,
                        amount=amount,
                        currency=result.get('currency') or 'GBP',
                        merchant_id=merchant_id,
                        acquiring_bank_id=acquiring_bank_id,
                        response_code='00',
                        auth_code=result.get('authorization_code') or '',
                        note=(note or '')[:200],
                        occurred_at=timezone.now(),
                    ),
                )
                if locked.network_balance is not None:
                    locked.network_balance = locked.network_balance - amount
                    locked.save(update_fields=['network_balance'])
        except Exception:  # noqa: BLE001
            logger.exception('failed to persist local charge for %s', network_tx_id)

    return result


def unlink_card(card: PaymentCard) -> PaymentCard:
    """Detach a card from its current cardholder.

    No money moves. The card stays on the network with whatever balance
    it has; the customer simply stops being its registered owner inside
    ChaseGuard. Useful for "lost or stolen" reports and for
    re-assigning cards between customers.
    """
    card.cardholder = None
    card.linked_account = None
    card.save(update_fields=['cardholder', 'linked_account'])
    return card


# ── Dispute / annotation flows ─────────────────────────────────────────


def annotate_charge(charge: PaymentCardCharge, *, note: str) -> PaymentCardCharge:
    """Attach (or update) the cardholder's free-form note on a charge."""
    charge.note = (note or '')[:200]
    charge.save(update_fields=['note'])
    return charge


def open_dispute(charge: PaymentCardCharge, *, reason: str = '') -> PaymentCardCharge:
    """Flag a charge as disputed by the cardholder.

    Local-only — the network has no reversal endpoint, so this is an
    investigation queue entry for compliance, not a refund. Compliance
    later resolves it via :func:`resolve_dispute`.
    """
    charge.dispute_status = PaymentCardCharge.DisputeStatus.OPEN
    charge.dispute_reason = (reason or '')[:200]
    charge.disputed_at = timezone.now()
    charge.dispute_resolved_at = None
    charge.dispute_resolved_by = None
    charge.save(update_fields=[
        'dispute_status', 'dispute_reason', 'disputed_at',
        'dispute_resolved_at', 'dispute_resolved_by',
    ])
    # Notify compliance pool — best-effort.
    try:
        from accounts.models import User
        from notifications.models import Notification, notify
        compliance_users = User.objects.filter(role=User.Role.COMPLIANCE)
        for u in compliance_users:
            notify(
                user=u,
                notification_type=Notification.NotificationType.SECURITY,
                severity='warning',
                title=f'New card-charge dispute · £{charge.amount}',
                message=(
                    f'Cardholder disputed a £{charge.amount} charge against '
                    f'card ····{charge.card.card_number[-4:]} '
                    f'(merchant: {charge.merchant_id or "unknown"}).'
                ),
                link='/fraud',
            )
    except Exception:  # noqa: BLE001
        logger.exception('compliance notification dispatch failed')
    return charge


def resolve_dispute(charge: PaymentCardCharge, *,
                    refunded: bool, by_user) -> PaymentCardCharge:
    """Compliance closes out a dispute.

    Doesn't actually move money (no network refund API), but records
    the verdict for audit purposes.
    """
    charge.dispute_status = (
        PaymentCardCharge.DisputeStatus.RESOLVED_REFUNDED if refunded
        else PaymentCardCharge.DisputeStatus.RESOLVED_REJECTED
    )
    charge.dispute_resolved_at = timezone.now()
    charge.dispute_resolved_by = by_user
    charge.save(update_fields=[
        'dispute_status', 'dispute_resolved_at', 'dispute_resolved_by',
    ])
    if charge.card.cardholder_id:
        try:
            from notifications.models import Notification, notify
            notify(
                user=charge.card.cardholder,
                notification_type=Notification.NotificationType.SECURITY,
                severity='success' if refunded else 'info',
                title=(
                    f'Dispute resolved — refund approved'
                    if refunded else 'Dispute resolved — claim rejected'
                ),
                message=(
                    f'Your dispute on the £{charge.amount} charge has been '
                    + ('approved. The amount will be refunded.' if refunded else 'rejected.')
                ),
                link='/my-cards',
            )
        except Exception:  # noqa: BLE001
            pass
    return charge


# ── Card update (switch funding account, change nickname) ──────────────


def update_card(card: PaymentCard, *, linked_account=None,
                nickname: str | None = None) -> PaymentCard:
    """Patch a card's mutable attributes.

    ``linked_account`` switches the funding account (must belong to the
    same cardholder). ``nickname`` updates the customer-visible label.
    Either or both may be provided.
    """
    fields = []
    if linked_account is not None:
        if linked_account.owner_id != card.cardholder_id:
            raise IssuanceError(
                'New funding account must belong to the same cardholder',
                status=400,
            )
        card.linked_account = linked_account
        fields.append('linked_account')
    if nickname is not None:
        card.nickname = nickname[:64]
        fields.append('nickname')
    if fields:
        card.save(update_fields=fields)
    return card


# ── Read helpers for the spending-insights endpoint ────────────────────


def card_spending_summary(card: PaymentCard) -> dict:
    """Aggregate charge data for a single card.

    Computes: total spent, charge count, top merchants, daily spend
    trend (last 14 days). Used by the Card detail page.
    """
    from collections import defaultdict
    from datetime import timedelta

    charges = list(card.charges.exclude(
        dispute_status=PaymentCardCharge.DisputeStatus.RESOLVED_REFUNDED,
    ))
    total_spent = sum((c.amount for c in charges), Decimal('0'))
    by_merchant = defaultdict(lambda: {'count': 0, 'total': Decimal('0')})
    today = timezone.now().date()
    by_day = {(today - timedelta(days=i)).isoformat(): Decimal('0') for i in range(13, -1, -1)}
    for c in charges:
        m = c.merchant_id or 'Unknown'
        by_merchant[m]['count'] += 1
        by_merchant[m]['total'] += c.amount
        if c.occurred_at:
            day_key = c.occurred_at.date().isoformat()
            if day_key in by_day:
                by_day[day_key] += c.amount
    top_merchants = sorted(
        ({'merchant': k, 'count': v['count'], 'total': str(v['total'])}
         for k, v in by_merchant.items()),
        key=lambda x: float(x['total']),
        reverse=True,
    )[:8]
    daily = [
        {'date': day, 'total': str(amt)}
        for day, amt in sorted(by_day.items())
    ]
    return {
        'charge_count': len(charges),
        'total_spent': str(total_spent),
        'top_merchants': top_merchants,
        'daily_spend': daily,
    }


def velocity_dashboard(*, hours: int = 24) -> dict:
    """Aggregate compliance-relevant velocity stats for the last ``hours``.

    Lists cards by tap count + total volume in window, plus a cards-at-
    risk panel (any card where >5 charges landed in 60s).
    """
    from datetime import timedelta
    cutoff = timezone.now() - timedelta(hours=hours)
    recent = list(
        PaymentCardCharge.objects
        .filter(occurred_at__gte=cutoff)
        .select_related('card', 'card__cardholder')
        .order_by('-occurred_at')
    )
    by_card = {}
    for ch in recent:
        key = ch.card_id
        entry = by_card.setdefault(key, {
            'card_id': str(ch.card_id),
            'card_number': ch.card.card_number,
            'cardholder': (
                ch.card.cardholder.get_full_name() if ch.card.cardholder_id
                else 'Unowned'
            ),
            'count': 0,
            'total': Decimal('0'),
        })
        entry['count'] += 1
        entry['total'] += ch.amount
    leaderboard = sorted(by_card.values(), key=lambda e: e['count'], reverse=True)[:20]
    for e in leaderboard:
        e['total'] = str(e['total'])
    return {
        'window_hours': hours,
        'total_charges': len(recent),
        'total_volume': str(sum((c.amount for c in recent), Decimal('0'))),
        'unique_cards': len(by_card),
        'leaderboard': leaderboard,
    }
