"""
Email dispatch helpers for critical notifications.

Design goals:

* **Defensive** — a failed send never bubbles up to the caller. Banking
  operations must still complete even if SMTP is down.
* **Asynchronous by default in prod** — sends are handed to Celery so the
  HTTP request thread is not blocked by SMTP latency. Can be toggled to
  synchronous for tests via ``NOTIFICATION_EMAIL_SYNC=True``.
* **Severity-gated** — only ``warning`` / ``critical`` notifications trigger
  email (plus any explicit SECURITY type, regardless of severity). Low-value
  events stay in the in-app feed only.

Public API:

* :func:`send_security_email` — fire-and-forget wrapper used by notify()
  and the 2FA / login paths directly.
* :func:`should_email_for_notification` — tiny policy helper so callers can
  decide whether to pay for an email.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape

logger = logging.getLogger(__name__)


# Notification types that always trigger an email regardless of severity
_ALWAYS_EMAIL_TYPES = {
    'security',
    'fraud_flag',
    'fraud_blocked',
}

# Severities that trigger email for any notification type
_ALWAYS_EMAIL_SEVERITIES = {
    'warning',
    'critical',
}


def should_email_for_notification(notification_type: str, severity: str) -> bool:
    """Decide whether a given in-app notification warrants an email too."""
    if notification_type in _ALWAYS_EMAIL_TYPES:
        return True
    if severity in _ALWAYS_EMAIL_SEVERITIES:
        return True
    return False


def _render_html(title: str, message: str, cta_url: str = '') -> str:
    """Render a minimal branded HTML email body.

    We keep this inline (no template file) so the email layer has zero
    filesystem dependencies and is easy to mock in tests.
    """
    cta_html = ''
    if cta_url:
        cta_html = (
            f'<p style="margin:24px 0;">'
            f'<a href="{escape(cta_url)}" '
            f'style="background:#003A70;color:#fff;padding:10px 18px;'
            f'text-decoration:none;border-radius:4px;font-weight:600;">'
            f'Review activity</a></p>'
        )
    return f"""<!doctype html>
<html><body style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;
 background:#f4f6f8;margin:0;padding:24px;color:#1a1a1a;">
  <div style="max-width:560px;margin:0 auto;background:#fff;border-radius:8px;
       padding:32px;box-shadow:0 2px 4px rgba(0,0,0,0.06);">
    <div style="font-size:14px;color:#003A70;font-weight:700;letter-spacing:1px;">
      CHASEGUARD SECURITY
    </div>
    <h1 style="font-size:22px;margin:12px 0 16px;">{escape(title)}</h1>
    <p style="line-height:1.6;color:#333;">{escape(message)}</p>
    {cta_html}
    <hr style="border:none;border-top:1px solid #eee;margin:24px 0;">
    <p style="font-size:12px;color:#888;line-height:1.5;">
      This is an automated security notification from ChaseGuard.
      If you didn't expect this message, please change your password
      immediately and contact our fraud team.
    </p>
  </div>
</body></html>"""


def _send_now(
    recipient: str,
    subject: str,
    message: str,
    title: str,
    cta_url: str = '',
) -> bool:
    """Actually hit the email backend. Never raises."""
    if not recipient:
        return False
    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient],
        )
        msg.attach_alternative(_render_html(title, message, cta_url), 'text/html')
        sent = msg.send(fail_silently=False)
        return bool(sent)
    except Exception as exc:  # pragma: no cover - belt-and-braces log
        logger.warning('Security email send failed for %s: %s', recipient, exc)
        return False


def send_security_email(
    user,
    title: str,
    message: str,
    cta_url: str = '',
    subject_prefix: str = '[ChaseGuard]',
) -> bool:
    """Send a security-related email to ``user``.

    Returns ``True`` when the send was successfully dispatched inline, or
    ``False`` when skipped / deferred to Celery. Safe to call even if the
    user has no email set.
    """
    email = getattr(user, 'email', None)
    if not email:
        return False

    subject = f"{subject_prefix} {title}"

    # Prefer the async path in production so we never block the request.
    if not getattr(settings, 'NOTIFICATION_EMAIL_SYNC', True):
        try:
            from .tasks import send_security_email_task
            send_security_email_task.delay(
                email, subject, message, title, cta_url,
            )
            return False
        except Exception as exc:  # pragma: no cover - broker down
            logger.warning('Celery dispatch failed, falling back to inline send: %s', exc)

    return _send_now(email, subject, message, title, cta_url)
