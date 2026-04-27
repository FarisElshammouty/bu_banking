"""
Analytics views - Phase 3.

Customers manage their own budgets and savings goals.
Categories are shared and editable only by admin/compliance staff.
"""
from datetime import date
from decimal import Decimal
from django.db.models import Sum, Q
from rest_framework import generics, permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError

from drf_spectacular.utils import extend_schema

from accounts.permissions import IsStaffRole
from .models import SpendingCategory, Budget, SavingsGoal
from .serializers import (
    SpendingCategorySerializer,
    BudgetSerializer,
    SavingsGoalSerializer,
)


# ---------- Spending Categories ----------

@extend_schema(tags=['Analytics'])
class SpendingCategoryListCreateView(generics.ListCreateAPIView):
    """List all categories (any user) or create one (staff only)."""
    queryset = SpendingCategory.objects.all()
    serializer_class = SpendingCategorySerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [permissions.IsAuthenticated(), IsStaffRole()]
        return [permissions.IsAuthenticated()]


@extend_schema(tags=['Analytics'])
class SpendingCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, or delete a category (staff only for write ops)."""
    queryset = SpendingCategory.objects.all()
    serializer_class = SpendingCategorySerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            return [permissions.IsAuthenticated(), IsStaffRole()]
        return [permissions.IsAuthenticated()]


# ---------- Budgets ----------

@extend_schema(tags=['Analytics'])
class BudgetListCreateView(generics.ListCreateAPIView):
    """List user's budgets or create a new one."""
    serializer_class = BudgetSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Budget.objects.filter(user=self.request.user).select_related('category')
        # Optional month filter (YYYY-MM)
        month_str = self.request.query_params.get('month')
        if month_str:
            try:
                year, month = month_str.split('-')
                qs = qs.filter(month__year=int(year), month__month=int(month))
            except (ValueError, TypeError):
                pass
        return qs

    def perform_create(self, serializer):
        # Normalize month to first of month
        month = serializer.validated_data.get('month')
        if month:
            month = month.replace(day=1)
        serializer.save(user=self.request.user, month=month)


@extend_schema(tags=['Analytics'])
class BudgetDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve/update/delete a budget owned by the current user."""
    serializer_class = BudgetSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Budget.objects.filter(user=self.request.user).select_related('category')


# ---------- Savings Goals ----------

@extend_schema(tags=['Analytics'])
class SavingsGoalListCreateView(generics.ListCreateAPIView):
    """List user's savings goals or create a new one."""
    serializer_class = SavingsGoalSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return SavingsGoal.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


@extend_schema(tags=['Analytics'])
class SavingsGoalDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve/update/delete a savings goal owned by the current user."""
    serializer_class = SavingsGoalSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return SavingsGoal.objects.filter(user=self.request.user)


@extend_schema(tags=['Analytics'])
class ContributeSavingsGoalView(APIView):
    """Contribute an amount to a savings goal."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            goal = SavingsGoal.objects.get(pk=pk, user=request.user)
        except SavingsGoal.DoesNotExist:
            return Response(
                {'detail': 'Savings goal not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        amount = request.data.get('amount')
        try:
            amount = Decimal(str(amount))
        except (TypeError, ValueError):
            raise ValidationError({'amount': 'Invalid amount.'})

        if amount <= 0:
            raise ValidationError({'amount': 'Amount must be greater than zero.'})

        was_complete = goal.is_complete
        goal.current_amount = goal.current_amount + amount
        if goal.current_amount >= goal.target_amount:
            goal.status = SavingsGoal.GoalStatus.COMPLETED
        goal.save(update_fields=['current_amount', 'status', 'updated_at'])

        # Fire notification for milestones (25/50/75/100%)
        from notifications.models import Notification, notify
        pct = goal.progress_percent
        if goal.is_complete and not was_complete:
            notify(
                user=request.user,
                notification_type=Notification.NotificationType.GOAL_COMPLETED,
                severity='success',
                title=f'Goal Reached: {goal.name}!',
                message=f'You hit your £{goal.target_amount} target for "{goal.name}". Well done!',
                link='/goals',
                goal_id=str(goal.id),
            )
        elif pct >= 75 and goal.current_amount - amount < goal.target_amount * Decimal('0.75'):
            notify(
                user=request.user,
                notification_type=Notification.NotificationType.GOAL_MILESTONE,
                severity='info',
                title=f'75% of the way to "{goal.name}"',
                message=f'You\'ve saved £{goal.current_amount} of £{goal.target_amount}.',
                link='/goals',
                goal_id=str(goal.id),
            )
        elif pct >= 50 and goal.current_amount - amount < goal.target_amount * Decimal('0.50'):
            notify(
                user=request.user,
                notification_type=Notification.NotificationType.GOAL_MILESTONE,
                severity='info',
                title=f'Halfway there! "{goal.name}"',
                message=f'You\'ve saved £{goal.current_amount} of £{goal.target_amount}.',
                link='/goals',
                goal_id=str(goal.id),
            )

        return Response(SavingsGoalSerializer(goal).data)


# ---------- Wellness summary ----------

@extend_schema(tags=['Analytics'])
class FinancialWellnessView(APIView):
    """Aggregated wellness snapshot for the current user.

    Returns totals for budgets (this month), savings goals, and categorised spending.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from banking.models import Transaction

        today = date.today()
        month_start = today.replace(day=1)
        if month_start.month == 12:
            month_end = date(month_start.year + 1, 1, 1)
        else:
            month_end = date(month_start.year, month_start.month + 1, 1)

        # Budgets for the current month
        budgets = Budget.objects.filter(
            user=request.user,
            month=month_start,
        ).select_related('category')
        budget_data = BudgetSerializer(budgets, many=True).data

        # Savings goals summary
        goals = SavingsGoal.objects.filter(user=request.user)
        total_saved = goals.aggregate(total=Sum('current_amount'))['total'] or Decimal('0.00')
        total_target = goals.aggregate(total=Sum('target_amount'))['total'] or Decimal('0.00')

        # Categorised spending this month
        txns = Transaction.objects.filter(
            sender_account__owner=request.user,
            status=Transaction.TransactionStatus.COMPLETED,
            created_at__date__gte=month_start,
            created_at__date__lt=month_end,
            transaction_type__in=['transfer', 'payment'],
        ).select_related('business')

        categories = list(SpendingCategory.objects.all())
        category_totals = {cat.id: {
            'category_id': str(cat.id),
            'name': cat.name,
            'color': cat.color,
            'icon': cat.icon,
            'amount': Decimal('0.00'),
        } for cat in categories}
        uncategorised = Decimal('0.00')
        total_spent = Decimal('0.00')

        for txn in txns:
            text = f"{txn.description or ''} {txn.business.name if txn.business else ''}"
            matched = False
            for cat in categories:
                if cat.matches(text):
                    category_totals[cat.id]['amount'] += txn.amount
                    matched = True
                    break
            if not matched:
                uncategorised += txn.amount
            total_spent += txn.amount

        # Convert Decimal to str for JSON
        category_breakdown = [
            {**v, 'amount': str(v['amount'])}
            for v in category_totals.values()
        ]

        return Response({
            'month': month_start.isoformat(),
            'total_spent_this_month': str(total_spent),
            'uncategorised_spending': str(uncategorised),
            'budgets': budget_data,
            'savings_summary': {
                'total_saved': str(total_saved),
                'total_target': str(total_target),
                'active_goals': goals.filter(status=SavingsGoal.GoalStatus.ACTIVE).count(),
                'completed_goals': goals.filter(status=SavingsGoal.GoalStatus.COMPLETED).count(),
            },
            'category_breakdown': category_breakdown,
        })
