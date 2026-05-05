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
    """Contribute an amount to a savings goal.

    Real money move: debits the chosen source account, increments the
    goal's current_amount, and books a TRANSFER transaction so the
    contribution shows up in the customer's transaction history. All
    three writes are atomic with row-level locking on the source
    account so concurrent contributions can't double-debit.

    Body: ``{amount, source_account_id?}``. If ``source_account_id``
    is omitted, the goal's ``linked_account`` is used. If neither is
    available, the request is rejected.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        from django.db import transaction as db_transaction
        from banking.models import BankAccount, Transaction

        try:
            goal = SavingsGoal.objects.select_related('linked_account').get(
                pk=pk, user=request.user,
            )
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

        # Resolve the source account — explicit beats goal's link.
        source_id = request.data.get('source_account_id') or (
            str(goal.linked_account_id) if goal.linked_account_id else None
        )
        if not source_id:
            raise ValidationError({
                'source_account_id': (
                    'Pick an account to fund this contribution from, or '
                    'link one to the goal.'
                ),
            })

        with db_transaction.atomic():
            try:
                source = (
                    BankAccount.objects
                    .select_for_update()
                    .get(pk=source_id, owner=request.user)
                )
            except BankAccount.DoesNotExist:
                raise ValidationError({
                    'source_account_id': "Account not found or you don't own it.",
                })

            if not source.is_active:
                raise ValidationError({
                    'source_account_id': 'That account is not active.',
                })
            if source.balance < amount:
                raise ValidationError({
                    'amount': (
                        f'Insufficient funds — that account only has '
                        f'£{source.balance} available.'
                    ),
                })

            source.balance = source.balance - amount
            source.save(update_fields=['balance', 'updated_at'])

            was_complete = goal.is_complete
            goal.current_amount = goal.current_amount + amount
            if goal.current_amount >= goal.target_amount:
                goal.status = SavingsGoal.GoalStatus.COMPLETED
            goal.save(update_fields=['current_amount', 'status', 'updated_at'])

            # Book the contribution as a transfer so it appears in
            # the customer's transaction history alongside their other
            # money movements. receiver_account is None because the
            # money lives in the goal's counter, not in another bank
            # account on our books.
            Transaction.objects.create(
                transaction_type=Transaction.TransactionType.TRANSFER,
                sender_account=source,
                receiver_account=None,
                amount=amount,
                currency='GBP',
                status=Transaction.TransactionStatus.COMPLETED,
                description=f'Saved to: {goal.name}',
                initiated_by=request.user,
            )

        # Run budget-alert thresholds — a contribution debits the
        # source account so it counts as outflow against the user's
        # monthly budgets, the same as transfers and card payments.
        # Outside the atomic block: if this fails we don't want to
        # roll back the contribution itself, just log the telemetry
        # blip. The check is also idempotent (it dedupes notifications
        # by budget_id + month) so a retry would be safe.
        try:
            from .services import check_budget_alerts
            check_budget_alerts(request.user)
        except Exception:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).exception(
                'Budget-alert check failed for goal contribution',
            )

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


class SmartInsightsView(APIView):
    """GET /api/v1/analytics/insights/

    Personal spending insights computed on the fly: month-end forecast,
    transactions anomalous to THIS customer's normal pattern, and
    suggested budget caps per category. Powers the Dashboard "Smart
    Insights" widget.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .services import smart_insights
        return Response(smart_insights(request.user))


class SubscriptionsView(APIView):
    """GET /api/v1/analytics/subscriptions/

    Detected recurring charges (Netflix-style monthly subscriptions).
    Includes a ``dormant`` flag for charges that haven't landed in 60+
    days so the user can spot zombie subscriptions.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .services import detect_subscriptions
        subs = detect_subscriptions(request.user)
        return Response({
            'count': len(subs),
            'monthly_total': str(
                sum((Decimal(s['monthly_cost']) for s in subs), Decimal('0'))
            ),
            'annual_total': str(
                sum((Decimal(s['annual_cost']) for s in subs), Decimal('0'))
            ),
            'dormant_count': sum(1 for s in subs if s['dormant']),
            'subscriptions': subs,
        })


class SpendingComparisonView(APIView):
    """GET /api/v1/analytics/comparison/?period=month

    Compares the current period (month or week) against the prior one
    and returns deltas + per-category breakdown. Powers the dashboard
    "this month vs last month" overlay.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from datetime import timedelta
        from django.utils import timezone
        from banking.models import Transaction

        period = request.query_params.get('period', 'month')
        days = 7 if period == 'week' else 30
        today = timezone.now().date()
        cur_start = today - timedelta(days=days)
        prev_start = cur_start - timedelta(days=days)

        def total(start, end):
            return Transaction.objects.filter(
                sender_account__owner=request.user,
                status=Transaction.TransactionStatus.COMPLETED,
                created_at__date__gte=start,
                created_at__date__lt=end,
            ).exclude(
                receiver_account__owner=request.user,
            ).aggregate(s=Sum('amount'))['s'] or Decimal('0')

        cur_total = total(cur_start, today)
        prev_total = total(prev_start, cur_start)
        delta = cur_total - prev_total
        delta_pct = (
            float((delta / prev_total) * 100) if prev_total > 0 else None
        )

        return Response({
            'period': period,
            'current': {
                'start': cur_start.isoformat(),
                'end': today.isoformat(),
                'total': str(cur_total),
            },
            'previous': {
                'start': prev_start.isoformat(),
                'end': cur_start.isoformat(),
                'total': str(prev_total),
            },
            'delta': str(delta),
            'delta_pct': delta_pct,
            'direction': 'up' if delta > 0 else 'down' if delta < 0 else 'flat',
        })
