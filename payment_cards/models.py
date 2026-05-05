"""
Models linking the external payment-card network to ChaseGuard customers.

The payment network is the system of record for card balances — we never
duplicate that state. What we *do* store locally is:

    PaymentCard          our knowledge of which physical NFC tag belongs
                         to which customer (cardholder) and which of
                         their accounts paid for it (linked_account)

    PaymentCardCharge    a local mirror of every network charge we've
                         imported, so the cardholder can see a feed of
                         their tap-to-pay activity inside ChaseGuard

Accounting model (important):

    A card is a *prepaid* wallet. When Alice gets a £10 card, we debit
    her current account once at issuance — that £10 has left her bank
    balance. Subsequent merchant charges drain the card, NOT her bank
    account, so the sync task never touches account balances; it only
    records charges for visibility. This mirrors how a real prepaid
    Visa gift card works.
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models


class PaymentCard(models.Model):
    """A physical NFC tag programmed by this bank, optionally tied to a customer."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        # Cancelled cards are still on the network (we can't delete them
        # from there) but we won't sync charges to the cardholder. Useful
        # for "lost or stolen" reports.
        CANCELLED = 'cancelled', 'Cancelled'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # The 16-digit zero-padded number written to the NFC tag's NDEF
    # payload. Unique across our bank.
    card_number = models.CharField(max_length=16, unique=True, db_index=True)

    # The amount this card was loaded with at issuance. The live balance
    # lives on the network — query payment_cards.client.get_cards_summary
    # to read it (don't try to keep a copy here).
    starting_balance = models.DecimalField(
        max_digits=8, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    # Owner — null for "bank inventory" cards (e.g. the original 10 we
    # programmed before adding cardholder support). When a cardholder is
    # set, charges sync to their statement; when null, charges are
    # admin-visible only.
    cardholder = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payment_cards',
    )

    # The bank account that funded the load. Required when cardholder is
    # set, since that's the account we debited at issuance. Use SET_NULL
    # so closing an account doesn't cascade-delete card history.
    linked_account = models.ForeignKey(
        'banking.BankAccount',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='payment_cards',
    )

    # Audit — who at the bank programmed it. Useful for compliance.
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='cards_issued',
    )

    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.ACTIVE,
    )

    # Free-form label the customer or staff member can set. Shown in
    # the customer's "My Cards" widget so they can tell tags apart.
    nickname = models.CharField(max_length=64, blank=True, default='')

    issued_at = models.DateTimeField(auto_now_add=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)

    # ── Cached network state ──
    # Refreshed by ``payment_cards.sync_charges`` so reads of "what's
    # currently on the card" don't have to hit the upstream HTTPS API.
    # Null means "we haven't synced yet" rather than "£0".
    network_balance = models.DecimalField(
        max_digits=8, decimal_places=2,
        null=True, blank=True,
        help_text='Live network balance, cached for fast reads.',
    )
    network_balance_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-issued_at']
        indexes = [
            models.Index(fields=['cardholder']),
            models.Index(fields=['status']),
        ]

    @property
    def total_balance(self):
        """Bank reserve + currently-on-card. Null card balance = treated as 0."""
        from decimal import Decimal as _D
        on_card = self.network_balance if self.network_balance is not None else _D('0')
        bank = self.linked_account.balance if self.linked_account_id else _D('0')
        return bank + on_card

    def __str__(self):
        owner = self.cardholder.get_full_name() if self.cardholder else 'unowned'
        return f'Card ****{self.card_number[-4:]} ({owner})'


class PaymentCardCharge(models.Model):
    """A single tap-to-pay charge synced from the payment network.

    Keyed by ``network_tx_id`` so the sync task is idempotent — running
    it twice can't create duplicates. Stored separately from the main
    Transaction model because (a) it doesn't move bank-account balances
    (the card is a prepaid wallet, already drained at issuance), and
    (b) we want to record network-specific fields like the auth code.
    """

    class DisputeStatus(models.TextChoices):
        NONE = 'none', 'Not disputed'
        OPEN = 'open', 'Open dispute'
        RESOLVED_REFUNDED = 'resolved_refunded', 'Resolved — refunded'
        RESOLVED_REJECTED = 'resolved_rejected', 'Resolved — rejected'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Dedup key. The payment network's transaction UUID — we use it as
    # a unique constraint so re-running the sync is a no-op for already-
    # imported charges.
    network_tx_id = models.CharField(max_length=64, unique=True)

    card = models.ForeignKey(
        PaymentCard,
        on_delete=models.CASCADE,
        related_name='charges',
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    currency = models.CharField(max_length=3, default='GBP')
    merchant_id = models.CharField(max_length=64, blank=True, default='')
    # When set, this is the destination bank UUID we (or another team)
    # routed the charge to. Lets us render "paid to Team 4" instead of
    # an opaque merchant_id string.
    acquiring_bank_id = models.CharField(max_length=64, blank=True, default='')

    # 00 = approved, 14 = unregistered, 51 = insufficient, etc.
    response_code = models.CharField(max_length=4, blank=True, default='')
    auth_code = models.CharField(max_length=12, blank=True, default='')

    # When the network reports the charge happened (not when we synced).
    occurred_at = models.DateTimeField(null=True, blank=True)

    # When we imported it.
    imported_at = models.DateTimeField(auto_now_add=True)

    # Cardholder annotations — free-form note attached after the fact
    # ("Coffee with Sarah") so it shows on the customer's feed.
    note = models.CharField(max_length=200, blank=True, default='')

    # Dispute workflow — local-only, no network reversal capability.
    dispute_status = models.CharField(
        max_length=24, choices=DisputeStatus.choices, default=DisputeStatus.NONE,
    )
    dispute_reason = models.CharField(max_length=200, blank=True, default='')
    disputed_at = models.DateTimeField(null=True, blank=True)
    dispute_resolved_at = models.DateTimeField(null=True, blank=True)
    dispute_resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='disputes_resolved',
    )

    class Meta:
        ordering = ['-occurred_at', '-imported_at']
        indexes = [
            models.Index(fields=['card', '-occurred_at']),
            models.Index(fields=['-imported_at']),
            models.Index(fields=['dispute_status']),
        ]

    def __str__(self):
        return f'£{self.amount} on ****{self.card.card_number[-4:]} @ {self.merchant_id}'

    @property
    def is_disputed(self):
        return self.dispute_status != self.DisputeStatus.NONE
