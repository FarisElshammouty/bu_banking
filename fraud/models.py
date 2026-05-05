"""
Fraud detection models — FraudRule and FraudAlert.
Rules define configurable fraud checks; alerts track triggered detections.
"""
import uuid
from django.conf import settings
from django.db import models


class FraudRule(models.Model):
    """A configurable fraud detection rule or ML model entry."""

    class RuleType(models.TextChoices):
        BUILTIN = 'builtin', 'Built-in Rule'
        ML = 'ml', 'Machine Learning Model'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True, help_text='Registry key matching the Python rule class')
    description = models.TextField(blank=True)
    rule_type = models.CharField(max_length=10, choices=RuleType.choices, default=RuleType.BUILTIN)
    parameters = models.JSONField(default=dict, blank=True, help_text='Rule-specific configuration')
    risk_points = models.PositiveIntegerField(
        default=0, help_text='Maximum risk points this rule can contribute (0-100)'
    )
    is_blocking = models.BooleanField(
        default=False, help_text='If True, triggered transactions are held PENDING for review'
    )
    is_active = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(default=0, help_text='Lower runs first')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['priority', 'name']

    def __str__(self):
        status = 'active' if self.is_active else 'inactive'
        return f"{self.name} ({self.rule_type}, {self.risk_points}pts, {status})"


class FraudAlert(models.Model):
    """A fraud detection alert linked to a transaction and the rule that triggered it."""

    class AlertStatus(models.TextChoices):
        OPEN = 'open', 'Open'
        INVESTIGATING = 'investigating', 'Investigating'
        RESOLVED = 'resolved', 'Resolved'
        FALSE_POSITIVE = 'false_positive', 'False Positive'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transaction = models.ForeignKey(
        'banking.Transaction',
        on_delete=models.PROTECT,
        related_name='fraud_alerts',
    )
    rule = models.ForeignKey(
        FraudRule,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='alerts',
        help_text='Null when alert comes from combined score or ML model',
    )
    score_contribution = models.PositiveIntegerField(
        default=0, help_text='Points this trigger contributed to the risk score'
    )
    # Explainability payload: list of {factor, contribution, detail}
    # describing WHY the score is what it is. Compliance-grade: every
    # alert can be defended with a per-feature breakdown rather than
    # an opaque number.
    explanation = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=20,
        choices=AlertStatus.choices,
        default=AlertStatus.OPEN,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='assigned_fraud_alerts',
    )
    resolution_notes = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='resolved_fraud_alerts',
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['transaction']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        rule_name = self.rule.name if self.rule else 'combined'
        return f"Alert [{self.status}] on {self.transaction.reference} — {rule_name}"
