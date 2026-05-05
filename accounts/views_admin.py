"""
Admin-only system-health views.

These power the admin analytics dashboard: real-time totals, the 30-day
activity curve, and a leaderboard of the riskiest accounts. Everything here
is behind `IsBankAdmin` — no other role should see system-wide metrics.
"""
import time
from datetime import timedelta
from decimal import Decimal

import pyotp
from django.contrib.auth import get_user_model
from django.db.models import Count, Sum, Q, Avg
from django.db.models.functions import TruncDate
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from banking.models import BankAccount, Transaction
from fraud.models import FraudAlert
from compliance.models import AuditLog
from notifications.models import Notification, notify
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


# ════════════════════════════════════════════
#  OTP Override Console (admin-only)
# ════════════════════════════════════════════
#
# Two endpoints that let an admin view the live TOTP code for any
# user with 2FA enabled, and force-disable 2FA without going through
# the user's password+code flow.
#
# This is intentionally a "demo / live-support" tool, not a
# production-grade pattern. Real banks would never let staff see a
# user's current OTP. We add it because:
#   1. The expo demo needs a way to log in as a customer who has 2FA
#      enabled without bringing their phone to the demo machine.
#   2. Customers who lock themselves out of their authenticator need
#      a recovery path — admin force-disable is the simplest one.
#
# Every action is auto-logged via the standard AuditLogMiddleware,
# and force-disable also fires a SECURITY notification to the user
# so they know their 2FA was turned off.

@extend_schema(
    tags=['Admin'],
    summary='Live OTP override console — list every user with 2FA enabled + their current code',
    description=(
        'Returns one entry per user with `totp_enabled=True` containing '
        'their **current 6-digit TOTP code** and seconds until the next '
        'rotation. Intended to power the admin "OTP Override" page which '
        'polls this endpoint every few seconds. '
        '\n\n**Security note:** this exposes live OTPs to admins. It is a '
        'deliberate demo / live-support tool, not a production pattern — '
        'every call lands in the audit log.'
    ),
    responses={
        200: OpenApiResponse(
            description='List of OTP-enabled users with their current codes.',
        ),
    },
)
class OTPOverviewView(APIView):
    """GET /api/v1/admin/otp-overview/ — list every 2FA-enabled user + their live code."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request):
        # 30-second TOTP window; compute server-side so the response is
        # the source of truth (avoids client-clock drift).
        period = 30
        now_epoch = int(time.time())
        seconds_remaining = period - (now_epoch % period)

        users = (
            User.objects
            .filter(totp_enabled=True)
            .exclude(totp_secret='')
            .order_by('role', 'last_name', 'first_name', 'email')
        )

        rows = []
        for u in users:
            # If the secret is somehow corrupt we still want the row to
            # render (so the admin can disable + re-enroll the user)
            # rather than 500 the whole endpoint.
            current_code = '------'
            try:
                current_code = pyotp.TOTP(u.totp_secret).now()
            except Exception:  # noqa: BLE001
                pass

            rows.append({
                'user_id': str(u.id),
                'email': u.email,
                'full_name': u.get_full_name() or u.email,
                'role': u.role,
                'current_otp': current_code,
                'confirmed_at': u.totp_confirmed_at.isoformat() if u.totp_confirmed_at else None,
                'backup_codes_remaining': len(u.backup_codes or []),
            })

        return Response({
            'generated_at': timezone.now().isoformat(),
            'server_epoch': now_epoch,
            'period_seconds': period,
            'seconds_remaining': seconds_remaining,
            'count': len(rows),
            'users': rows,
        })


@extend_schema(
    tags=['Admin'],
    summary='Force-disable 2FA on any user (admin override)',
    description=(
        'Disables 2FA for the user identified by `user_id`. Unlike '
        '`/auth/2fa/disable/` this does **not** require the user\'s '
        'password or current OTP — it\'s an admin override for support / '
        'recovery scenarios. '
        '\n\nClears `totp_secret`, `backup_codes`, and `totp_confirmed_at`. '
        'Auto-fires a SECURITY notification to the affected user so the '
        'event lands in their feed and audit log.'
    ),
)
class AdminDisableOTPView(APIView):
    """POST /api/v1/admin/otp-disable/<user_id>/ — admin force-disable 2FA."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request, user_id):
        try:
            target = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response(
                {'detail': 'User not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not target.totp_enabled:
            return Response(
                {'detail': '2FA is not enabled for this user.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Block admins from disabling their own 2FA via this endpoint —
        # they should use the regular /auth/2fa/disable/ flow which
        # confirms the action with their password. Stops a compromised
        # admin session from silently weakening itself.
        if target.id == request.user.id:
            return Response(
                {'detail': 'Use /auth/2fa/disable/ to disable your own 2FA.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        target.totp_enabled = False
        target.totp_secret = ''
        target.backup_codes = []
        target.totp_confirmed_at = None
        target.save(update_fields=[
            'totp_enabled', 'totp_secret', 'backup_codes', 'totp_confirmed_at',
        ])

        # Notify the affected user so they can re-enroll (and so they
        # know an admin touched their security settings).
        try:
            notify(
                user=target,
                notification_type=Notification.NotificationType.SECURITY,
                severity='warning',
                title='Two-Factor Authentication Disabled',
                message=(
                    'An administrator disabled 2FA on your account. '
                    'Please re-enable it from Security Settings as soon as possible.'
                ),
                link='/settings/security',
            )
        except Exception:  # noqa: BLE001
            pass

        return Response({
            'message': f'2FA disabled for {target.email}.',
            'user_id': str(target.id),
        })
