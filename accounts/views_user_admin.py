"""
Admin "Manage Account" views.

Powers the admin user-management page where bank admins can:

  • View any user's profile, login state, account count, balances
  • Edit their profile + role + active/verified flags
  • Reset their password (set-direct OR send reset email)
  • Force-logout all their active sessions
  • Force-disable their 2FA (lives in views_admin.AdminDisableOTPView)
  • Permanently delete their account

Every endpoint is admin-only (`IsBankAdmin`) and lands in the audit log
via the standard middleware. Safeguards prevent admins from destroying
their own account or evicting their own sessions through this surface
(they should use the regular self-service flows for that, which require
password confirmation).
"""
import logging
import secrets
import string
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from compliance.models import AuditLog
from notifications.models import Notification, notify
from .email_tokens import issue_token
from .models import EmailToken
from .permissions import IsBankAdmin

User = get_user_model()
logger = logging.getLogger(__name__)


def _generate_temp_password(length: int = 16) -> str:
    """Cryptographically random password the admin can hand to the user.

    Uses an alphanumeric+symbol alphabet that's still typeable over a
    phone call. Rejects ambiguous characters (l/I/1/0/O) to avoid
    transcription errors.
    """
    alphabet = (
        string.ascii_uppercase.replace('O', '').replace('I', '')
        + string.ascii_lowercase.replace('l', '').replace('o', '')
        + string.digits.replace('0', '').replace('1', '')
        + '!@#$%^&*-_=+'
    )
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def _blacklist_all_refresh_tokens(user) -> int:
    """Evict every live session for a user. Returns the count blacklisted."""
    count = 0
    try:
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
        from rest_framework_simplejwt.tokens import RefreshToken
        for ot in OutstandingToken.objects.filter(user=user):
            try:
                RefreshToken(ot.token).blacklist()
                count += 1
            except Exception:  # already blacklisted / expired — skip
                continue
    except Exception:  # pragma: no cover — token_blacklist app missing
        logger.warning('Could not blacklist refresh tokens for %s', user.email)
    return count


# ════════════════════════════════════════════
#  Password reset (admin override)
# ════════════════════════════════════════════

@extend_schema(
    tags=['Admin'],
    summary='Reset a user\'s password (admin override)',
    description=(
        'Two modes selectable via the `mode` body field:\n\n'
        '• **`mode=set`** (default) — generates a strong random password, '
        'sets it on the account, and returns it ONCE in the response so '
        'the admin can read it to the user over the phone. The new '
        'password is never stored in plaintext anywhere — Django hashes '
        'it on `set_password()` before save.\n\n'
        '• **`mode=email`** — issues a normal 1-hour password-reset '
        'token and emails the link to the user. Identical to the user '
        'self-service flow.\n\n'
        'In either case all the user\'s active sessions are evicted '
        '(refresh tokens blacklisted) so any in-flight attacker session '
        'dies immediately. The affected user receives a SECURITY '
        'notification.'
    ),
)
class AdminResetPasswordView(APIView):
    """POST /api/v1/users/<user_id>/password-reset/ — admin password reset."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request, pk):
        try:
            target = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'detail': 'User not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Block self-mutation — admins should use the standard
        # /auth/password/reset/ flow which requires email + token.
        if target.id == request.user.id:
            return Response(
                {'detail': 'Use the regular reset flow for your own password.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mode = (request.data.get('mode') or 'set').lower()

        if mode == 'email':
            # Reuse the existing single-use token machinery.
            raw = issue_token(
                user=target,
                purpose=EmailToken.Purpose.PASSWORD_RESET,
                ttl=timedelta(hours=1),
                requested_ip=request.META.get('REMOTE_ADDR'),
            )
            # Build the reset link off the request origin, mirroring
            # the self-service _build_link helper.
            origin = (
                request.META.get('HTTP_ORIGIN')
                or request.META.get('HTTP_REFERER', '').rstrip('/')
                or 'http://localhost:3000'
            )
            link = f'{origin.rstrip("/")}/reset-password?token={raw}'

            try:
                from notifications.emails import send_security_email
                send_security_email(
                    user=target,
                    title='Password reset requested by an administrator',
                    message=(
                        'An administrator has triggered a password reset for '
                        'your account. The link below is valid for 1 hour. '
                        'If you did not expect this, contact support.'
                    ),
                    cta_url=link,
                    cta_label='Reset password',
                )
            except Exception:  # noqa: BLE001
                logger.warning('Failed to send admin-reset email to %s', target.email)

            return Response({
                'message': f'Reset link emailed to {target.email}.',
                'mode': 'email',
            })

        # Default: set-direct — generate, hash, return once
        new_password = _generate_temp_password()
        target.set_password(new_password)
        target.save(update_fields=['password'])
        evicted = _blacklist_all_refresh_tokens(target)

        try:
            notify(
                user=target,
                notification_type=Notification.NotificationType.SECURITY,
                severity='warning',
                title='Password Changed by Administrator',
                message=(
                    'Your password was reset by an administrator and any '
                    'active sessions were signed out. If you did not request '
                    'this, contact support immediately.'
                ),
                link='/settings/security',
            )
        except Exception:
            pass

        return Response({
            'message': f'Password reset for {target.email}.',
            'mode': 'set',
            'new_password': new_password,
            'sessions_evicted': evicted,
            'warning': 'Show this password to the user once — it is not stored.',
        })


# ════════════════════════════════════════════
#  Force logout
# ════════════════════════════════════════════

@extend_schema(
    tags=['Admin'],
    summary='Force-logout all of a user\'s active sessions',
    description=(
        'Blacklists every outstanding refresh token for the target '
        'user. Their access tokens stay valid until they expire (≤30 '
        'min) but no new ones can be minted, so all sessions die '
        'within the access-token TTL. Useful for "this account looks '
        'compromised, kick everyone off" scenarios.'
    ),
)
class AdminForceLogoutView(APIView):
    """POST /api/v1/users/<user_id>/force-logout/ — evict all sessions."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def post(self, request, pk):
        try:
            target = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'detail': 'User not found.'}, status=status.HTTP_404_NOT_FOUND)

        if target.id == request.user.id:
            return Response(
                {'detail': 'Use the regular logout endpoint for your own session.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        evicted = _blacklist_all_refresh_tokens(target)

        if evicted:
            try:
                notify(
                    user=target,
                    notification_type=Notification.NotificationType.SECURITY,
                    severity='warning',
                    title='Signed out by an administrator',
                    message=(
                        f'{evicted} active session{"s" if evicted != 1 else ""} '
                        'were terminated by an administrator. Please sign in again.'
                    ),
                    link='/login',
                )
            except Exception:
                pass

        return Response({
            'message': f'Evicted {evicted} session{"s" if evicted != 1 else ""}.',
            'sessions_evicted': evicted,
        })


# ════════════════════════════════════════════
#  Per-user audit trail
# ════════════════════════════════════════════

@extend_schema(
    tags=['Admin'],
    summary='Recent activity for one user',
    description=(
        'Returns the last 50 audit log entries for the specified user. '
        'Powers the "Recent Activity" panel on the admin manage-account '
        'page so the admin can spot odd patterns (logins from new IPs, '
        'failed attempts, etc.) without leaving the page.'
    ),
)
class AdminUserActivityView(APIView):
    """GET /api/v1/users/<user_id>/activity/ — recent audit entries."""
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]

    def get(self, request, pk):
        try:
            target = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({'detail': 'User not found.'}, status=status.HTTP_404_NOT_FOUND)

        limit = min(int(request.query_params.get('limit', 50)), 200)
        entries = (
            AuditLog.objects
            .filter(user=target)
            .order_by('-timestamp')[:limit]
        )

        return Response({
            'user_id': str(target.id),
            'count': len(entries),
            'entries': [
                {
                    'id': str(e.id),
                    'timestamp': e.timestamp.isoformat(),
                    'action': e.action,
                    'resource': e.resource,
                    'resource_id': e.resource_id or '',
                    'http_method': e.http_method,
                    'status_code': e.status_code,
                    'ip_address': e.ip_address or '',
                }
                for e in entries
            ],
        })
