"""
Celery tasks for the banking app.

Currently: process due scheduled payments daily.
"""
import csv
import io
import logging
from datetime import date, timedelta
from decimal import Decimal
from celery import shared_task
from django.core.files.base import ContentFile
from django.db import transaction as db_transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

logger = logging.getLogger(__name__)


CSV_EXPORT_HEADERS = [
    'Reference', 'Date', 'Type', 'Status',
    'Sender Account', 'Receiver Account',
    'Amount (GBP)', 'Description',
    'Risk Score', 'Flagged',
]


@shared_task(name='banking.build_transaction_csv', bind=True)
def build_transaction_csv(self, export_id: str):
    """Materialize a CsvExport's underlying query into a CSV file.

    Runs off the request thread so the user can trigger a year-long
    export without blocking the web worker or hitting a proxy timeout.

    Idempotent per export_id — safe to re-enqueue on retry.
    """
    from .models import CsvExport, Transaction

    try:
        export = CsvExport.objects.select_related('user').get(pk=export_id)
    except CsvExport.DoesNotExist:
        logger.warning('CsvExport %s vanished before task ran', export_id)
        return {'status': 'missing', 'id': export_id}

    # If this is a retry of a task that already completed, short-circuit.
    if export.status == CsvExport.Status.COMPLETED:
        return {'status': 'already-done', 'id': export_id}

    export.mark_running()

    try:
        user = export.user
        filters = export.filters or {}

        # Scope: staff users see every transaction; customers only see
        # transactions touching one of their own accounts.
        if user.is_staff_role:
            qs = Transaction.objects.all()
        else:
            account_ids = user.bank_accounts.values_list('id', flat=True)
            qs = Transaction.objects.filter(
                Q(sender_account__in=account_ids) |
                Q(receiver_account__in=account_ids)
            )
        qs = qs.select_related('sender_account', 'receiver_account')

        start = parse_date(filters['start']) if filters.get('start') else None
        end = parse_date(filters['end']) if filters.get('end') else None
        if start:
            qs = qs.filter(created_at__date__gte=start)
        if end:
            qs = qs.filter(created_at__date__lte=end)
        if not start and not end:
            qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=90))

        qs = qs.order_by('-created_at')

        # Buffer the CSV in memory and write it to the FileField via
        # ContentFile. For multi-hundred-MB exports you'd stream straight
        # to S3 via boto3 — fine here given demo-scale data volumes.
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_EXPORT_HEADERS)

        row_count = 0
        for t in qs.iterator(chunk_size=500):
            writer.writerow([
                t.reference,
                t.created_at.isoformat(timespec='seconds'),
                t.transaction_type,
                t.status,
                t.sender_account.account_number if t.sender_account else '',
                t.receiver_account.account_number if t.receiver_account else '',
                f'{t.amount:.2f}',
                (t.description or '').replace('\n', ' ').replace('\r', ' '),
                t.risk_score,
                'yes' if t.is_flagged else 'no',
            ])
            row_count += 1

        filename = f"transactions_{export.id}.csv"
        # save=True persists the FileField path back to the row before
        # mark_completed runs — otherwise the file lives on disk but the
        # model column stays empty and download URLs come back as null.
        export.file.save(
            filename,
            ContentFile(buf.getvalue().encode('utf-8')),
            save=True,
        )
        export.mark_completed(row_count)

        # Best-effort notification — user can poll, or we ping them once.
        try:
            from notifications.models import Notification, notify
            notify(
                user=export.user,
                notification_type=Notification.NotificationType.SYSTEM,
                severity='info',
                title='Your CSV export is ready',
                message=f'{row_count} transactions are ready to download.',
                link='/transactions',
            )
        except Exception:
            logger.exception('Notification dispatch failed for export %s', export_id)

        return {'status': 'completed', 'id': export_id, 'rows': row_count}

    except Exception as exc:
        logger.exception('CSV export %s failed', export_id)
        export.mark_failed(exc)
        return {'status': 'failed', 'id': export_id, 'error': str(exc)}


@shared_task(name='banking.process_scheduled_payments')
def process_scheduled_payments():
    """Execute every scheduled payment whose next_run_date <= today.

    Runs daily via Celery beat. Also callable manually for demos.
    """
    from .models import BankAccount, ScheduledPayment, Transaction
    from notifications.models import Notification, notify

    today = timezone.localdate()
    due = ScheduledPayment.objects.filter(
        status=ScheduledPayment.Status.ACTIVE,
        next_run_date__lte=today,
    ).select_related('sender_account', 'user')

    processed = 0
    failed = 0

    for sp in due:
        try:
            with db_transaction.atomic():
                sender = BankAccount.objects.select_for_update().get(pk=sp.sender_account_id)
                try:
                    receiver = BankAccount.objects.select_for_update().get(
                        account_number=sp.receiver_account_number,
                        sort_code=sp.receiver_sort_code,
                    )
                except BankAccount.DoesNotExist:
                    sp.runs_failed += 1
                    sp.status = ScheduledPayment.Status.FAILED
                    sp.save(update_fields=['runs_failed', 'status', 'updated_at'])
                    notify(
                        user=sp.user,
                        notification_type=Notification.NotificationType.SYSTEM,
                        severity='warning',
                        title=f'Scheduled payment failed: {sp.nickname or "Payment"}',
                        message=f'Recipient account not found. Payment paused.',
                        link='/scheduled-payments',
                    )
                    failed += 1
                    continue

                if not sender.is_active or not receiver.is_active:
                    sp.runs_failed += 1
                    sp.status = ScheduledPayment.Status.FAILED
                    sp.save(update_fields=['runs_failed', 'status', 'updated_at'])
                    failed += 1
                    continue

                if sender.balance < sp.amount:
                    sp.runs_failed += 1
                    sp.save(update_fields=['runs_failed', 'updated_at'])
                    notify(
                        user=sp.user,
                        notification_type=Notification.NotificationType.SYSTEM,
                        severity='warning',
                        title=f'Scheduled payment skipped: {sp.nickname or "Payment"}',
                        message=f'Insufficient funds for £{sp.amount} payment. Will retry next cycle.',
                        link='/scheduled-payments',
                    )
                    # Advance next run date anyway to avoid infinite retry same day
                    next_date = sp.compute_next_date(today)
                    if next_date is None or (sp.end_date and next_date > sp.end_date):
                        sp.status = ScheduledPayment.Status.COMPLETED
                        sp.save(update_fields=['status', 'updated_at'])
                    else:
                        sp.next_run_date = next_date
                        sp.save(update_fields=['next_run_date', 'updated_at'])
                    failed += 1
                    continue

                # Move money
                sender.balance -= sp.amount
                receiver.balance += sp.amount
                sender.save(update_fields=['balance', 'updated_at'])
                receiver.save(update_fields=['balance', 'updated_at'])

                txn = Transaction.objects.create(
                    sender_account=sender,
                    receiver_account=receiver,
                    transaction_type=Transaction.TransactionType.TRANSFER,
                    amount=sp.amount,
                    currency=sp.currency,
                    status=Transaction.TransactionStatus.COMPLETED,
                    description=sp.description or f'Scheduled: {sp.nickname or "Payment"}',
                    initiated_by=sp.user,
                )

                # Book-keeping
                sp.last_run_date = today
                sp.runs_completed += 1
                next_date = sp.compute_next_date(today)
                if sp.frequency == ScheduledPayment.Frequency.ONE_OFF:
                    sp.status = ScheduledPayment.Status.COMPLETED
                elif next_date and sp.end_date and next_date > sp.end_date:
                    sp.status = ScheduledPayment.Status.COMPLETED
                elif next_date:
                    sp.next_run_date = next_date
                sp.save()

                notify(
                    user=sp.user,
                    notification_type=Notification.NotificationType.TRANSFER_SENT,
                    severity='success',
                    title=f'Scheduled payment sent: £{sp.amount}',
                    message=f'{sp.nickname or "Scheduled payment"} to ****{sp.receiver_account_number[-4:]} completed.',
                    link='/transactions',
                    transaction_id=str(txn.id),
                    amount=str(sp.amount),
                )

                # Budget threshold check (don't block on failure)
                try:
                    from analytics.services import check_budget_alerts
                    check_budget_alerts(sender.owner)
                except Exception:
                    pass

                processed += 1
        except Exception as e:
            failed += 1
            try:
                sp.runs_failed += 1
                sp.save(update_fields=['runs_failed', 'updated_at'])
            except Exception:
                pass
            continue

    return {'processed': processed, 'failed': failed, 'date': str(today)}
