"""Analytics service helpers - budget threshold checks, notifications, etc.

These live outside of views/serializers so they can be called from any layer
(banking transfer serializer, Celery tasks, management commands) without
pulling in DRF machinery.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal


def check_budget_alerts(user):
    """Recompute monthly spent for each of the user's budgets and fire
    BUDGET_WARNING (>=80%) / BUDGET_EXCEEDED (>=100%) notifications.

    Each (budget, month, threshold) pair is notified at most once — subsequent
    spends that stay above the line will not spam the user. Crossing from
    warning into exceeded does fire a second notification of a distinct type.
    """
    from .models import Budget
    from .serializers import BudgetSerializer
    from notifications.models import Notification, notify

    today = date.today()
    month_start = today.replace(day=1)

    budgets = (
        Budget.objects
        .filter(user=user, month=month_start)
        .select_related('category')
    )
    if not budgets.exists():
        return []

    serializer = BudgetSerializer()
    fired = []

    for budget in budgets:
        if budget.amount <= 0:
            continue

        spent = serializer._get_spent(budget)
        pct = float(spent / budget.amount * Decimal('100'))

        budget_id_str = str(budget.id)
        month_str = month_start.isoformat()

        def _already_notified(ntype):
            return Notification.objects.filter(
                user=user,
                notification_type=ntype,
                metadata__budget_id=budget_id_str,
                metadata__month=month_str,
            ).exists()

        if pct >= 100 and not _already_notified(
            Notification.NotificationType.BUDGET_EXCEEDED
        ):
            notify(
                user=user,
                notification_type=Notification.NotificationType.BUDGET_EXCEEDED,
                severity='critical',
                title=f'Budget Exceeded: {budget.category.name}',
                message=(
                    f'You have spent £{spent} against your '
                    f'£{budget.amount} {budget.category.name} budget this month.'
                ),
                link='/wellness',
                budget_id=budget_id_str,
                month=month_str,
                category=budget.category.name,
                spent=str(spent),
                amount=str(budget.amount),
            )
            fired.append(('exceeded', budget_id_str))
        elif pct >= 80 and not _already_notified(
            Notification.NotificationType.BUDGET_WARNING
        ):
            notify(
                user=user,
                notification_type=Notification.NotificationType.BUDGET_WARNING,
                severity='warning',
                title=f'Budget Warning: {budget.category.name}',
                message=(
                    f'You are at {pct:.0f}% of your £{budget.amount} '
                    f'{budget.category.name} budget (£{spent} spent).'
                ),
                link='/wellness',
                budget_id=budget_id_str,
                month=month_str,
                category=budget.category.name,
                spent=str(spent),
                amount=str(budget.amount),
            )
            fired.append(('warning', budget_id_str))

    return fired
