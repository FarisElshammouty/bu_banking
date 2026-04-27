"""
Analytics serializers - Phase 3.
"""
from decimal import Decimal
from rest_framework import serializers
from .models import SpendingCategory, Budget, SavingsGoal


class SpendingCategorySerializer(serializers.ModelSerializer):
    """Serializer for spending categories."""

    class Meta:
        model = SpendingCategory
        fields = [
            'id', 'name', 'keywords', 'icon', 'color',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class BudgetSerializer(serializers.ModelSerializer):
    """Serializer for monthly budgets with spent/remaining calculations."""

    category_name = serializers.CharField(source='category.name', read_only=True)
    category_color = serializers.CharField(source='category.color', read_only=True)
    category_icon = serializers.CharField(source='category.icon', read_only=True)
    spent = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()
    progress_percent = serializers.SerializerMethodField()

    class Meta:
        model = Budget
        fields = [
            'id', 'category', 'category_name', 'category_color', 'category_icon',
            'amount', 'month', 'spent', 'remaining', 'progress_percent',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def _get_spent(self, budget):
        """Calculate how much has been spent in this category this month."""
        from banking.models import Transaction
        from django.db.models import Sum
        from datetime import date

        # Get start and end of budget month
        start = budget.month.replace(day=1)
        if start.month == 12:
            end = date(start.year + 1, 1, 1)
        else:
            end = date(start.year, start.month + 1, 1)

        keywords = budget.category.keyword_list()
        if not keywords:
            return Decimal('0.00')

        # Find user's outgoing transactions in this month
        txns = Transaction.objects.filter(
            sender_account__owner=budget.user,
            status=Transaction.TransactionStatus.COMPLETED,
            created_at__date__gte=start,
            created_at__date__lt=end,
            transaction_type__in=['transfer', 'payment'],
        )

        # Filter by keyword match in description or business name
        matched = []
        for txn in txns:
            text = f"{txn.description or ''} {txn.business.name if txn.business else ''}".lower()
            if any(kw in text for kw in keywords):
                matched.append(txn.amount)

        return sum(matched, Decimal('0.00'))

    def get_spent(self, obj):
        return str(self._get_spent(obj))

    def get_remaining(self, obj):
        spent = self._get_spent(obj)
        return str(max(Decimal('0.00'), obj.amount - spent))

    def get_progress_percent(self, obj):
        if obj.amount <= 0:
            return 0.0
        spent = self._get_spent(obj)
        return min(100.0, float(spent / obj.amount * 100))


class SavingsGoalSerializer(serializers.ModelSerializer):
    """Serializer for savings goals."""

    progress_percent = serializers.FloatField(read_only=True)
    is_complete = serializers.BooleanField(read_only=True)
    linked_account_number = serializers.CharField(
        source='linked_account.account_number', read_only=True, default=None,
    )

    class Meta:
        model = SavingsGoal
        fields = [
            'id', 'name', 'target_amount', 'current_amount', 'target_date',
            'linked_account', 'linked_account_number', 'icon', 'status',
            'progress_percent', 'is_complete',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'progress_percent', 'is_complete',
            'created_at', 'updated_at',
        ]

    def validate_linked_account(self, account):
        """Ensure the account belongs to the current user."""
        if account is None:
            return account
        user = self.context['request'].user
        if account.owner != user:
            raise serializers.ValidationError(
                "You can only link your own accounts to a savings goal."
            )
        return account
