"""
Django admin configuration for fraud detection models.
"""
from django.contrib import admin
from .models import FraudRule, FraudAlert


@admin.register(FraudRule)
class FraudRuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'rule_type', 'risk_points', 'is_blocking', 'is_active', 'priority')
    list_filter = ('is_active', 'is_blocking', 'rule_type')
    search_fields = ('name', 'description')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(FraudAlert)
class FraudAlertAdmin(admin.ModelAdmin):
    list_display = ('get_reference', 'get_rule_name', 'score_contribution', 'status', 'assigned_to', 'created_at')
    list_filter = ('status', 'rule')
    search_fields = ('transaction__reference', 'resolution_notes')
    raw_id_fields = ('transaction', 'assigned_to', 'resolved_by')
    readonly_fields = ('id', 'created_at')

    @admin.display(description='Transaction')
    def get_reference(self, obj):
        return obj.transaction.reference

    @admin.display(description='Rule')
    def get_rule_name(self, obj):
        return obj.rule.name if obj.rule else '—'
