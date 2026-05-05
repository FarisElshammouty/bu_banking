import os
from celery import Celery
from celery.schedules import crontab

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'extra_credit_union.settings')

app = Celery('extra_credit_union')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

# Periodic tasks
app.conf.beat_schedule = {
    'process-scheduled-payments-daily': {
        'task': 'banking.process_scheduled_payments',
        # Every day at 01:30 UTC — early enough to catch early-morning users
        'schedule': crontab(hour=1, minute=30),
    },
    'sync-payment-card-charges': {
        'task': 'payment_cards.sync_charges',
        # Every minute — the operation is cheap (single GET + dedup check)
        # and customers expect their tap-to-pay activity to show up
        # almost immediately in their feed.
        'schedule': 60.0,
    },
}
