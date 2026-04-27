"""Celery tasks for notifications (email dispatch)."""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(
    name='notifications.send_security_email',
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
)
def send_security_email_task(
    self,
    recipient: str,
    subject: str,
    message: str,
    title: str,
    cta_url: str = '',
):
    """Send a security email from the Celery worker.

    Retries with exponential backoff on any exception — a transient SMTP
    blip shouldn't drop a fraud alert email.
    """
    # Import lazily so the worker boot doesn't need Django's mail backend
    # wired up before tasks module is imported.
    from .emails import _send_now

    sent = _send_now(recipient, subject, message, title, cta_url)
    if not sent:
        logger.warning('Security email to %s not sent (backend returned 0)', recipient)
    return bool(sent)
