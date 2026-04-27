"""
Admin-only system-health views.

These power the admin analytics dashboard: real-time totals, the 30-day
activity curve, and a leaderboard of the riskiest accounts. Everything here
is behind `IsBankAdmin` — no other role should see system-wide metrics.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Sum, Q, Avg
from django.db.models.functions import TruncDate
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from banking.models import BankAccount, Transaction
from fraud.models import FraudAlert
from compliance.models import AuditLog
from notifications.models import Notification
from .permissions import IsBankAdmin

User = get_user_model()


def _safe_sum(qs, field='amount'):
    return qs.aggregate(total=Sum(field))['total'] or Decimal('0.00')


@extend_schema(
    tags=['Admin'],
    summary='System-wide health snapshot',
    description=(
        'A one-shot dump of KPIs and time-series for the admin dashboard. '
        'Everything is computed live — no pre-aggregation — so it\'s safe '
        'to poll every 30 seconds without worrying about stale data.'
    ),
    responses={
        200: OpenApiResponse(
            description='KPIs, 30-day activity curve, top-fraud accounts.',
        ),
    },
)
class AdminDashboardView(APIView):
    """GET /api/v1/admin/dashboard/ — system health snapshot for bank admins."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        now = timezone.now()
        thirty_days_ago = now - timedelta(days=30)
        twenty_four_hours_ago = now - timedelta(hours=24)
        start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)

        # ── Headline KPIs ──
        user_counts = User.objects.aggregate(
            total=Count('id'),
            customers=Count('id', filter=Q(role='customer')),
            staff=Count('id', filter=Q(role__in=['teller', 'compliance', 'admin'])),
            verified=Count('id', filter=Q(is_verified=True)),
            two_fa_enabled=Count('id', filter=Q(totp_enabled=True)),
            active=Count('id', filter=Q(is_active=True)),
        )

        accounts_total = BankAccount.objects.count()
        balance_held = _safe_sum(
            BankAccount.objects.filter(status=BankAccount.AccountStatus.ACTIVE),
            'balance',
        )

        txns_today = Transaction.objects.filter(created_at__gte=start_of_today).count()
        txns_24h = Transaction.objects.filter(created_at__gte=twenty_four_hours_ago).count()
        volume_24h = _safe_sum(
            Transaction.objects.filter(
                created_at__gte=twenty_four_hours_ago,
                status=Transaction.TransactionStatus.COMPLETED,
            )
        )

        open_alerts = FraudAlert.objects.filter(
            status__in=[FraudAlert.AlertStatus.OPEN, FraudAlert.AlertStatus.INVESTIGATING],
        ).count()
        alerts_24h = FraudAlert.objects.filter(created_at__gte=twenty_four_hours_ago).count()

        # Fraud approval stats for the week
        resolved_week = FraudAlert.objects.filter(
            resolved_at__gte=thirty_days_ago,
        )
        fp_rate = 0
        total_resolved = resolved_week.count()
        if total_resolved:
            fp_count = resolved_week.filter(
                status=FraudAlert.AlertStatus.FALSE_POSITIVE
            ).count()
            fp_rate = round(100 * fp_count / total_resolved, 1)

        # ── 30-day activity curve ──
        daily = (
            Transaction.objects.filter(created_at__gte=thirty_days_ago)
            .annotate(day=TruncDate('created_at'))
            .values('day')
            .annotate(
                count=Count('id'),
                volume=Sum('amount'),
                flagged=Count('id', filter=Q(is_flagged=True)),
            )
            .order_by('day')
        )
        activity = [
            {
                'date': row['day'].isoformat(),
                'count': row['count'],
                'volume': str(row['volume'] or Decimal('0.00')),
                'flagged': row['flagged'],
            }
            for row in daily
        ]

        # ── 30-day alert curve (separate series so we can overlay on the chart) ──
        alerts_daily = (
            FraudAlert.objects.filter(created_at__gte=thirty_days_ago)
            .annotate(day=TruncDate('created_at'))
            .values('day')
            .annotate(count=Count('id'))
            .order_by('day')
        )
        alerts_curve = [
            {'date': row['day'].isoformat(), 'count': row['count']}
            for row in alerts_daily
        ]

        # ── Top 5 accounts by fraud alerts this month ──
        risky = (
            FraudAlert.objects.filter(created_at__gte=thirty_days_ago)
            .values('transaction__sender_account__id',
                    'transaction__sender_account__account_number',
                    'transaction__sender_account__owner__email')
            .annotate(alert_count=Count('id'), avg_risk=Avg('transaction__risk_score'))
            .exclude(transaction__sender_account__id=None)
            .order_by('-alert_count')[:5]
        )
        top_risky = [
            {
                'account_id': str(r['transaction__sender_account__id']),
                'account_number': r['transaction__sender_account__account_number'],
                'owner_email': r['transaction__sender_account__owner__email'],
                'alert_count': r['alert_count'],
                'avg_risk_score': round(r['avg_risk'] or 0, 1),
            }
            for r in risky
        ]

        # ── Audit volume snapshot (last 24h) ──
        audit_24h = AuditLog.objects.filter(timestamp__gte=twenty_four_hours_ago).count()
        # "Failed logins" = POST /auth/login/ that returned 4xx. Middleware tags
        # all login attempts with action='login', so we filter by status_code.
        failed_logins_24h = AuditLog.objects.filter(
            timestamp__gte=twenty_four_hours_ago,
            action=AuditLog.ActionType.LOGIN,
            status_code__gte=400,
        ).count()

        # ── Notification volume (mostly useful to confirm Celery is ticking) ──
        notifs_24h = Notification.objects.filter(created_at__gte=twenty_four_hours_ago).count()

        return Response({
            'generated_at': now.isoformat(),
            'users': user_counts,
            'accounts': {
                'total': accounts_total,
                'active': BankAccount.objects.filter(
                    status=BankAccount.AccountStatus.ACTIVE,
                ).count(),
                'frozen': BankAccount.objects.filter(
                    status=BankAccount.AccountStatus.FROZEN,
                ).count(),
                'total_balance_held': str(balance_held),
            },
            'transactions': {
                'count_today': txns_today,
                'count_24h': txns_24h,
                'volume_24h': str(volume_24h),
                'pending': Transaction.objects.filter(
                    status=Transaction.TransactionStatus.PENDING,
                ).count(),
                'flagged': Transaction.objects.filter(is_flagged=True).count(),
            },
            'fraud': {
                'open_alerts': open_alerts,
                'alerts_24h': alerts_24h,
                'false_positive_rate_30d': fp_rate,
                'total_resolved_30d': total_resolved,
            },
            'audit': {
                'entries_24h': audit_24h,
                'failed_logins_24h': failed_logins_24h,
            },
            'notifications_24h': notifs_24h,
            'activity_30d': activity,
            'alerts_curve_30d': alerts_curve,
            'top_risky_accounts': top_risky,
        })


@extend_schema(
    tags=['Admin'],
    summary='Quick system-health check',
    description=(
        'A minimal liveness/health-style response for an uptime-check cron '
        'or status page. Also exposes DB/backing-service reachability so '
        'ops can tell at a glance whether the stack is healthy.'
    ),
)
class AdminHealthView(APIView):
    """GET /api/v1/admin/health/ — lightweight health probe for ops."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        # DB check — a trivial count will fail loudly if the connection is down.
        db_ok = True
        try:
            User.objects.count()
        except Exception:  # noqa: BLE001
            db_ok = False

        return Response({
            'status': 'ok' if db_ok else 'degraded',
            'timestamp': timezone.now().isoformat(),
            'database': 'ok' if db_ok else 'error',
            'users_total': User.objects.count() if db_ok else None,
            'transactions_total': Transaction.objects.count() if db_ok else None,
        })
