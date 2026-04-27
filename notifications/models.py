"""
Notification model - in-app notifications for all user-facing events.
"""
import uuid
from django.conf import settings
from django.db import models


class Notification(models.Model):
    """An in-app notification for a user."""

    class NotificationType(models.TextChoices):
        FRAUD_FLAG = 'fraud_flag', 'Fraud Alert'
        FRAUD_BLOCKED = 'fraud_blocked', 'Transaction Blocked'
        TRANSFER_SENT = 'transfer_sent', 'Transfer Sent'
        TRANSFER_RECEIVED = 'transfer_received', 'Transfer Received'
        DEPOSIT_RECEIVED = 'deposit_received', 'Deposit Received'
        ROUNDUP_ACCRUED = 'roundup_accrued', 'Round-Up Accrued'
        BUDGET_EXCEEDED = 'budget_exceeded', 'Budget Exceeded'
        BUDGET_WARNING = 'budget_warning', 'Budget Warning'
        GOAL_COMPLETED = 'goal_completed', 'Savings Goal Reached'
        GOAL_MILESTONE = 'goal_milestone', 'Goal Milestone'
        ACCOUNT_CREATED = 'account_created', 'Account Created'
        SECURITY = 'security', 'Security Alert'
        SYSTEM = 'system', 'System'

    class NotificationSeverity(models.TextChoices):
        INFO = 'info', 'Info'
        SUCCESS = 'success', 'Success'
        WARNING = 'warning', 'Warning'
        CRITICAL = 'critical', 'Critical'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    notification_type = models.CharField(
        max_length=32,
        choices=NotificationType.choices,
    )
    severity = models.CharField(
        max_length=10,
        choices=NotificationSeverity.choices,
        default=NotificationSeverity.INFO,
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    link = models.CharField(
        max_length=500, blank=True,
        help_text='Optional frontend route to navigate to when clicked',
    )
    metadata = models.JSONField(
        default=dict, blank=True,
        help_text='Additional context (e.g. transaction_id, amount, account_id)',
    )
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'is_read', '-created_at']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f"[{self.severity}] {self.title} -> {self.user.email}"

    def mark_read(self):
        if not self.is_read:
            from django.utils import timezone
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=['is_read', 'read_at'])


def notify(user, notification_type, title, message, severity='info', link='', **metadata):
    """Convenience helper for creating a notification.

    When the notification is deemed high-value (security events, fraud
    alerts, or anything with severity ``warning`` / ``critical``), an email
    is also dispatched to the user. Email failures are swallowed so the
    in-app notification still persists.
    """
    notification = Notification.objects.create(
        user=user,
        notification_type=notification_type,
        severity=severity,
        title=title,
        message=message,
        link=link,
        metadata=metadata,
    )

    # Fire an email for high-value events only.
    try:
        from .emails import send_security_email, should_email_for_notification
        if should_email_for_notification(notification_type, severity):
            send_security_email(
                user=user,
                title=title,
                message=message,
                cta_url=link,
            )
    except Exception:
        # Never let an email failure kill the in-app notification path.
        import logging
        logging.getLogger(__name__).exception('notify email dispatch failed')

    return notification
