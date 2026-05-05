"""
Celery tasks for the payment-cards integration.

Right now there's just one — periodic syncing of charges from the
external payment network into our local PaymentCardCharge table.
Designed to be safe to run frequently (idempotent on network_tx_id) so
the customer's "My Cards" feed stays close to real-time.
"""
from __future__ import annotations

import logging

from celery import shared_task

from .services import sync_charges_from_network

logger = logging.getLogger(__name__)


@shared_task(name='payment_cards.sync_charges')
def sync_charges_task() -> dict:
    """Pull network charges into local PaymentCardCharge records.

    Returns the same summary dict ``services.sync_charges_from_network``
    produces. Logged at INFO so it shows up in operator dashboards
    without being noisy.
    """
    try:
        result = sync_charges_from_network()
    except Exception:
        logger.exception('payment-cards charge sync failed')
        raise
    logger.info(
        'payment-cards sync: imported=%s skipped=%s orphans=%s total=%s',
        result['imported'], result['skipped'],
        result['orphans_created'], result['total_seen'],
    )
    return result
