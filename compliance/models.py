"""
Audit logging for compliance and regulatory requirements.
Every API action is recorded with full context.
"""
import uuid
from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Immutable log of every API action in the system."""

    class ActionType(models.TextChoices):
        CREATE = 'create', 'Create'
        READ = 'read', 'Read'
        UPDATE = 'update', 'Update'
        DELETE = 'delete', 'Delete'
        LOGIN = 'login', 'Login'
        LOGOUT = 'logout', 'Logout'
        TRANSFER = 'transfer', 'Fund Transfer'
        DEPOSIT = 'deposit', 'Deposit'
        FRAUD_FLAG = 'fraud_flag', 'Fraud Flag'
        FRAUD_RESOLVE = 'fraud_resolve', 'Fraud Resolution'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='audit_logs',
    )
    action = models.CharField(max_length=20, choices=ActionType.choices)
    resource = models.CharField(max_length=100, help_text='API endpoint or resource name')
    resource_id = models.CharField(max_length=100, blank=True, help_text='ID of affected resource')
    detail = models.TextField(blank=True, help_text='Additional context')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    http_method = models.CharField(max_length=10, blank=True)
    status_code = models.IntegerField(null=True, blank=True)
    request_id = models.CharField(
        max_length=64, blank=True, db_index=True,
        help_text='Correlation ID shared with log lines + error screens',
    )
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['-timestamp']),
            models.Index(fields=['user']),
            models.Index(fields=['action']),
            models.Index(fields=['resource']),
            models.Index(fields=['request_id']),
        ]
        verbose_name = 'Audit Log'
        verbose_name_plural = 'Audit Logs'

    def __str__(self):
        user_str = self.user.email if self.user else 'Anonymous'
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {user_str} - {self.action} {self.resource}"
