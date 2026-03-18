"""
Celery tasks for fraud detection batch operations.
"""
import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def rescore_all_transactions():
    """
    Re-run the fraud scoring engine on all completed transactions.
    Useful after rule changes or model retraining to backfill risk scores.
    """
    from banking.models import Transaction
    from fraud.engine import score_transaction
    from django.utils import timezone

    transactions = Transaction.objects.filter(
        transaction_type='transfer',
        status='completed',
    ).select_related('sender_account', 'receiver_account', 'initiated_by')

    updated = 0
    for txn in transactions:
        if not txn.sender_account or not txn.receiver_account:
            continue

        context = {
            'amount': txn.amount,
            'sender_account': txn.sender_account,
            'receiver_account': txn.receiver_account,
            'user': txn.initiated_by,
            'hour_of_day': txn.created_at.hour,
            'description': txn.description,
        }

        result = score_transaction(context)
        if txn.risk_score != result.risk_score or txn.is_flagged != result.is_flagged:
            txn.risk_score = result.risk_score
            txn.is_flagged = result.is_flagged
            txn.save(update_fields=['risk_score', 'is_flagged', 'updated_at'])
            updated += 1

    logger.info('Rescored %d/%d transactions', updated, transactions.count())
    return {'total': transactions.count(), 'updated': updated}
