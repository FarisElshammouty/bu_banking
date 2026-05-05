"""
Django admin registrations for payment_cards.

Mostly read-only — the network is the system of record, so we don't
want admins editing PaymentCard fields and getting out of sync. The
admin is useful as a debugging surface during the lab demo.
"""
from django.contrib import admin

from .models import PaymentCard, PaymentCardCharge


@admin.register(PaymentCard)
class PaymentCardAdmin(admin.ModelAdmin):
    list_display = (
        'card_number', 'cardholder', 'linked_account',
        'starting_balance', 'status', 'issued_at',
    )
    list_filter = ('status', 'issued_at')
    search_fields = ('card_number', 'cardholder__email', 'nickname')
    readonly_fields = ('id', 'card_number', 'issued_at', 'last_synced_at')
    raw_id_fields = ('cardholder', 'linked_account', 'issued_by')


@admin.register(PaymentCardCharge)
class PaymentCardChargeAdmin(admin.ModelAdmin):
    list_display = (
        'network_tx_id', 'card', 'amount', 'merchant_id',
        'response_code', 'occurred_at',
    )
    list_filter = ('response_code', 'occurred_at')
    search_fields = ('network_tx_id', 'card__card_number', 'merchant_id')
    readonly_fields = (
        'id', 'network_tx_id', 'card', 'amount', 'currency',
        'merchant_id', 'response_code', 'auth_code',
        'occurred_at', 'imported_at',
    )

    def has_add_permission(self, request):
        # Charges are imported by the sync task only — no manual entry.
        return False
