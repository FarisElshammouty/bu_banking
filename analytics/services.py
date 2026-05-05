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


# ──────────────────────────────────────────────────────────────────────
# Personal spending insights (forecasts, anomalies, recommendations)
# ──────────────────────────────────────────────────────────────────────
#
# All read-only — no notifications fired, no DB writes. Computes a
# month-end spending forecast via simple linear extrapolation, flags
# transactions that are statistical outliers FOR THIS USER (mean + std
# of their last-90-day outflows), and recommends budgets per category
# based on the customer's historical median.
#
# Cheap to compute (single SUM + AVG + STDDEV queries) so this can
# safely back a Dashboard widget that re-renders on every page visit.


def _user_outflows(user, *, days: int):
    """Return a queryset of completed outgoing transactions for this user
    within the last ``days``."""
    from datetime import timedelta
    from django.utils import timezone
    from banking.models import BankAccount, Transaction
    cutoff = timezone.now() - timedelta(days=days)
    return Transaction.objects.filter(
        sender_account__owner=user,
        status=Transaction.TransactionStatus.COMPLETED,
        created_at__gte=cutoff,
    ).exclude(receiver_account__owner=user)  # exclude self-transfers


def spending_forecast(user) -> dict:
    """Linear-extrapolation forecast of end-of-month spending.

    Takes the running spend for the current calendar month and divides
    by days-elapsed, then projects out to days-in-month. Naive but
    transparent — any banker can sanity-check the math.
    """
    from datetime import timedelta
    from calendar import monthrange
    from django.db.models import Sum
    from django.utils import timezone

    today = timezone.now().date()
    month_start = today.replace(day=1)
    days_elapsed = (today - month_start).days + 1
    _, days_in_month = monthrange(today.year, today.month)

    from banking.models import Transaction
    total = Transaction.objects.filter(
        sender_account__owner=user,
        status=Transaction.TransactionStatus.COMPLETED,
        created_at__date__gte=month_start,
    ).exclude(receiver_account__owner=user).aggregate(
        s=Sum('amount'),
    )['s'] or Decimal('0')

    rate_per_day = (total / Decimal(days_elapsed)) if days_elapsed > 0 else Decimal('0')
    projected = (rate_per_day * Decimal(days_in_month)).quantize(Decimal('0.01'))

    # Compare to last month's actual for context
    last_month_end = month_start - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)
    last_total = Transaction.objects.filter(
        sender_account__owner=user,
        status=Transaction.TransactionStatus.COMPLETED,
        created_at__date__gte=last_month_start,
        created_at__date__lte=last_month_end,
    ).exclude(receiver_account__owner=user).aggregate(
        s=Sum('amount'),
    )['s'] or Decimal('0')

    delta_pct = None
    if last_total > 0:
        delta_pct = float(((projected - last_total) / last_total) * 100)

    return {
        'spent_so_far': str(total),
        'days_elapsed': days_elapsed,
        'days_in_month': days_in_month,
        'projected_end_of_month': str(projected),
        'last_month_total': str(last_total),
        'delta_vs_last_month_pct': delta_pct,
        'rate_per_day': str(rate_per_day.quantize(Decimal('0.01'))),
    }


def personal_anomalies(user, *, lookback_days: int = 90, top_n: int = 5) -> list[dict]:
    """Find recent transactions that are unusually large for THIS customer.

    Computes mean + std-deviation of the user's outflows over the
    lookback window, flags any transaction whose amount is > 2σ above
    the mean. Returns up to ``top_n`` most anomalous, newest first.

    Note: this is per-USER anomaly detection — a £200 charge that's
    normal for Alice may be a 4σ outlier for Frank. Distinct from the
    fraud system's bank-wide pattern matching.
    """
    import statistics
    qs = list(_user_outflows(user, days=lookback_days).values_list('amount', flat=True))
    if len(qs) < 5:
        # Not enough history to compute meaningful baseline.
        return []
    amounts = [float(a) for a in qs]
    mean = statistics.mean(amounts)
    sd = statistics.pstdev(amounts) or 1.0  # avoid /0 on uniform spend
    threshold = mean + 2 * sd

    from banking.models import Transaction
    recent = (
        _user_outflows(user, days=30)
        .filter(amount__gt=Decimal(str(threshold)))
        .select_related('sender_account', 'receiver_account', 'business')
        .order_by('-created_at')[:top_n]
    )
    out = []
    for t in recent:
        sigmas = (float(t.amount) - mean) / sd
        out.append({
            'id': str(t.id),
            'reference': t.reference,
            'amount': str(t.amount),
            'description': t.description,
            'created_at': t.created_at.isoformat(),
            'sigmas_above_normal': round(sigmas, 1),
            'your_typical': str(Decimal(str(round(mean, 2)))),
        })
    return out


def budget_recommendations(user) -> list[dict]:
    """Per-category median monthly spending → suggested budget.

    Looks back over the last 3 calendar months, groups categorised
    transactions by category, takes the median monthly amount, and
    rounds up to a friendly figure (£5 increments). Cardholder can
    accept the suggestion or set their own.
    """
    from collections import defaultdict
    from datetime import timedelta
    from django.utils import timezone
    from banking.models import Transaction

    today = timezone.now().date()
    cutoff = today - timedelta(days=90)
    txns = (
        Transaction.objects
        .filter(
            sender_account__owner=user,
            status=Transaction.TransactionStatus.COMPLETED,
            created_at__date__gte=cutoff,
        )
        .exclude(receiver_account__owner=user)
        .select_related('business')
    )

    # Group by (year-month, category_name)
    from analytics.models import SpendingCategory
    cats = list(SpendingCategory.objects.all())

    def categorise(txn):
        text = (txn.description or '').lower()
        if txn.business_id and txn.business and getattr(txn.business, 'category', None):
            return txn.business.category
        for c in cats:
            for kw in (c.keywords or '').lower().split(','):
                kw = kw.strip()
                if kw and kw in text:
                    return c.name
        return None

    by_cat_month = defaultdict(lambda: defaultdict(Decimal))
    for t in txns:
        cat = categorise(t)
        if not cat:
            continue
        ym = t.created_at.strftime('%Y-%m')
        by_cat_month[cat][ym] += t.amount

    recs = []
    for cat, monthly in by_cat_month.items():
        if len(monthly) < 2:
            continue  # need at least 2 months of data
        amounts = sorted(float(v) for v in monthly.values())
        # Median
        mid = len(amounts) // 2
        median = (amounts[mid] if len(amounts) % 2 else (amounts[mid - 1] + amounts[mid]) / 2)
        # Round up to nearest £5
        suggested = max(5, int(((median + 4) // 5) * 5))
        recs.append({
            'category': cat,
            'median_monthly_spend': round(median, 2),
            'suggested_budget': suggested,
            'months_of_data': len(monthly),
        })
    recs.sort(key=lambda r: r['suggested_budget'], reverse=True)
    return recs[:6]


def smart_insights(user) -> dict:
    """Aggregate every personal-insight signal into one payload."""
    return {
        'forecast': spending_forecast(user),
        'anomalies': personal_anomalies(user),
        'budget_recommendations': budget_recommendations(user),
    }


# ──────────────────────────────────────────────────────────────────────
# Subscription / recurring-charge detector
# ──────────────────────────────────────────────────────────────────────


def detect_subscriptions(user, *, lookback_days: int = 180,
                         min_occurrences: int = 3,
                         period_tolerance_days: int = 5) -> list[dict]:
    """Find recurring charges by clustering on (merchant, amount) pairs
    and checking their inter-arrival times.

    A "subscription" here = the same merchant charged the same (±£0.50)
    amount at roughly monthly intervals at least ``min_occurrences``
    times. Period must be within ``period_tolerance_days`` of monthly
    (e.g. 25-35 days between charges).

    Returns enriched records with monthly cost + last-charge date so
    the UI can flag dormant subscriptions.
    """
    from collections import defaultdict
    from datetime import timedelta
    from django.utils import timezone

    today = timezone.now()
    txns = list(
        _user_outflows(user, days=lookback_days)
        .order_by('created_at')
        .values('amount', 'description', 'created_at', 'business_id', 'reference')
    )
    # Cluster: bucket by merchant text (lowercased description prefix
    # before first digit) AND amount rounded to £0.50.
    def merchant_key(desc: str) -> str:
        s = (desc or '').strip().lower()
        # Trim trailing reference numbers / dates so "Netflix 2024-01"
        # and "Netflix 2024-02" group together.
        out = []
        for ch in s:
            if ch.isdigit():
                break
            out.append(ch)
        return ''.join(out).strip(' -')[:40] or '(unknown)'

    clusters = defaultdict(list)
    for t in txns:
        key = (merchant_key(t['description']), int(round(float(t['amount']) * 2)))
        clusters[key].append(t)

    subs = []
    for (merchant, amt_half_pence), group in clusters.items():
        if len(group) < min_occurrences:
            continue
        # Check spacing
        deltas = []
        for prev, curr in zip(group, group[1:]):
            d = (curr['created_at'] - prev['created_at']).days
            deltas.append(d)
        if not deltas:
            continue
        avg_period = sum(deltas) / len(deltas)
        # Monthly subscription = period in [30 - tol, 30 + tol]
        if not (30 - period_tolerance_days <= avg_period <= 30 + period_tolerance_days):
            continue
        last = group[-1]['created_at']
        days_since_last = (today - last).days
        amount = group[-1]['amount']
        subs.append({
            'merchant': merchant.title(),
            'amount': str(amount),
            'occurrences': len(group),
            'avg_period_days': round(avg_period, 1),
            'last_charge_at': last.isoformat(),
            'days_since_last_charge': days_since_last,
            'monthly_cost': str(amount),
            'annual_cost': str(amount * 12),
            'dormant': days_since_last > 60,  # not charged in 60+ days
            'first_seen_at': group[0]['created_at'].isoformat(),
        })
    subs.sort(key=lambda s: float(s['monthly_cost']), reverse=True)
    return subs
