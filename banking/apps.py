"""Banking app config + in-process scheduled-payment runner."""
import logging
import os
import sys
import threading
import time

from django.apps import AppConfig


logger = logging.getLogger(__name__)


# How often to scan for due scheduled payments. The Celery beat schedule
# has this at 01:30 daily; the in-process runner is a safety-net for
# environments where Celery isn't deployed (the demo dev box). At
# 5-minute granularity we still catch every due payment before any
# panel member would notice the lag.
TICK_SECONDS = 300
# Brief delay before the FIRST run so Django's app registry / DB are
# fully ready by the time we hit the queryset. Without this, an early
# tick on a cold start can race the migrations.
INITIAL_DELAY_SECONDS = 5


def _run_scheduled_payments_loop():
    """Forever-loop daemon thread that processes due payments.

    Identical semantics to the Celery beat task (banking.tasks.
    process_scheduled_payments) — uses the same task function so
    behaviour stays consistent whether the trigger is Celery or this
    in-process runner.

    Wrapped in broad except blocks so a single bad payment can't kill
    the loop — it logs and waits for the next tick.
    """
    time.sleep(INITIAL_DELAY_SECONDS)
    from .tasks import process_scheduled_payments
    while True:
        try:
            result = process_scheduled_payments()
            processed = result.get('processed', 0) if isinstance(result, dict) else 0
            failed = result.get('failed', 0) if isinstance(result, dict) else 0
            if processed or failed:
                logger.info(
                    'in-process scheduled-payment runner: processed=%s failed=%s',
                    processed, failed,
                )
        except Exception:  # noqa: BLE001
            logger.exception('scheduled-payment runner crashed; will retry next tick')
        time.sleep(TICK_SECONDS)


def _should_skip_runner() -> bool:
    """Don't start the background thread in contexts where it would
    do more harm than good."""
    # Tests — pytest's DB is wiped between runs, the loop would race
    # the test setup.
    if 'pytest' in sys.modules or 'PYTEST_CURRENT_TEST' in os.environ:
        return True
    # Management commands other than runserver — migrate, makemigrations,
    # shell, dumpdata, seed_data should NOT have a payment processor
    # running in the background.
    argv = sys.argv
    if len(argv) >= 2 and argv[1] != 'runserver':
        return True
    # runserver's autoreloader parent process — we want the thread to
    # live in the child (the actual reloaded server), not the parent
    # that respawns it.
    if os.environ.get('RUN_MAIN') != 'true' and '--noreload' not in argv:
        return True
    return False


class BankingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'banking'
    verbose_name = 'Core Banking'

    def ready(self):
        if _should_skip_runner():
            return
        thread = threading.Thread(
            target=_run_scheduled_payments_loop,
            daemon=True,
            name='ScheduledPaymentRunner',
        )
        thread.start()
        logger.info('Started in-process ScheduledPaymentRunner (every %ss)', TICK_SECONDS)
