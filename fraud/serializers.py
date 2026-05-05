"""
Serializers for fraud rules, alerts, and pending transaction management.
"""
from rest_framework import serializers
from banking.serializers import TransactionSerializer
from .models import FraudRule, FraudAlert


class FraudRuleSerializer(serializers.ModelSerializer):
    """Serializer for fraud rules — compliance/admin can toggle and adjust."""

    class Meta:
        model = FraudRule
        fields = [
            'id', 'name', 'description', 'rule_type', 'parameters',
            'risk_points', 'is_blocking', 'is_active', 'priority',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'name', 'rule_type', 'created_at', 'updated_at']


class FraudAlertSerializer(serializers.ModelSerializer):
    """Read serializer for fraud alerts with nested transaction and rule info."""
    transaction_detail = TransactionSerializer(source='transaction', read_only=True)
    rule_name = serializers.CharField(source='rule.name', read_only=True, default=None)
    assigned_to_email = serializers.CharField(
        source='assigned_to.email', read_only=True, default=None
    )
    resolved_by_email = serializers.CharField(
        source='resolved_by.email', read_only=True, default=None
    )

    class Meta:
        model = FraudAlert
        fields = [
            'id', 'transaction', 'transaction_detail', 'rule', 'rule_name',
            'score_contribution', 'explanation', 'status',
            'assigned_to', 'assigned_to_email',
            'resolution_notes', 'resolved_by', 'resolved_by_email',
            'resolved_at', 'created_at',
        ]
        read_only_fields = [
            'id', 'transaction', 'transaction_detail', 'rule', 'rule_name',
            'score_contribution', 'explanation', 'resolved_by', 'resolved_by_email',
            'resolved_at', 'created_at',
        ]


class FraudAlertResolveSerializer(serializers.Serializer):
    """Serializer for resolving a fraud alert."""
    status = serializers.ChoiceField(
        choices=['resolved', 'false_positive'],
        help_text='Resolution status',
    )
    resolution_notes = serializers.CharField(
        required=True, help_text='Explanation of the resolution'
    )
